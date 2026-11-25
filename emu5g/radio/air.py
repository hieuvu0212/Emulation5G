"""Emu5G Air Process (Radio Channel & PRACH Contention Hub).

Simulates the wireless medium (Uu interface) between gNBs/eNBs and UEs:
- Broadcast message distribution with physical sensitivity threshold filtering (RSRP >= -140 dBm).
- 4-step PRACH procedure with Contention Resolution and Backoff arbitration.
- Strictly uses LocalClock/SimClock for virtual time advancement (no time.sleep in protocol paths).
"""

import json
import logging
import math
import os
import queue
import random
import socket
import struct
import threading
import zlib
from typing import Any, Callable, Dict, List, Optional, Tuple

import yaml

from emu5g.common.simclock import LocalClock, SimClock
from emu5g.radio.channel import (
    FC_GHZ_N41,
    H_BS_M,
    H_UT_M,
    P_TX_DBM_DEFAULT,
    N_RE_TOTAL_DEFAULT,
    SENSITIVITY_THRESHOLD_DEFAULT,
    compute_pathloss_uma,
    compute_rsrp,
    is_signal_detectable,
)

logger = logging.getLogger("emu5g.radio.air")

# 3GPP TS 38.321 Table 7.2-1: Backoff Parameter values (ms)
BI_TABLE_MS = [5, 10, 20, 30, 40, 60, 80, 120, 160, 240, 320, 480, 960, 1920]

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
DEFAULT_CONFIG_PATH = os.path.join(PROJECT_ROOT, "radio_config.yaml")


def resolve_config_path(path: Optional[str] = None) -> str:
    """Resolve configuration file path without relying on current working directory.
    - If path is None or 'radio_config.yaml', returns DEFAULT_CONFIG_PATH in PROJECT_ROOT.
    - If path is absolute, returns path.
    - If path is relative, resolves relative to PROJECT_ROOT.
    """
    if not path or path == "radio_config.yaml":
        return DEFAULT_CONFIG_PATH
    if os.path.isabs(path):
        return path
    return os.path.join(PROJECT_ROOT, path)


def send_framed_msg(sock: socket.socket, data: dict) -> None:
    """Send JSON message with 4-byte Big-endian length prefix (PLAN §1.5)."""
    raw = json.dumps(data).encode("utf-8")
    header = struct.pack(">I", len(raw))
    sock.sendall(header + raw)


def recv_exact(sock: socket.socket, n: int) -> bytes:
    """Read exactly `n` bytes from socket to prevent fragmentation / concatenation."""
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("Socket closed prematurely")
        buf.extend(chunk)
    return bytes(buf)


def recv_framed_msg(sock: socket.socket) -> Optional[dict]:
    """Receive JSON message with 4-byte Big-endian length prefix."""
    try:
        header = recv_exact(sock, 4)
        length = struct.unpack(">I", header)[0]
        if length > 10 * 1024 * 1024:
            raise ValueError(f"Message frame too large: {length}")
        body = recv_exact(sock, length)
        return json.loads(body.decode("utf-8"))
    except (ConnectionError, OSError, ValueError, json.JSONDecodeError):
        return None


class AirProcess:
    """Air Process (TCP 127.0.0.1:38400) managing wireless propagation and RACH contention."""

    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 38400,
        config_path: str = "radio_config.yaml",
        clock: Optional[Any] = None,
        config: Optional[dict] = None,
    ) -> None:
        if not host.startswith("127.0.0."):
            raise ValueError(f"Security policy violation: host {host} must be local loopback (127.0.0.x)")

        self.host = host
        self.port = port
        self.clock = clock
        self.config_path = config_path

        # Load radio configuration
        self.config = config if config is not None else self._load_config(config_path)

        channel_cfg = self.config.get("channel", {})
        self.fc_ghz = float(channel_cfg.get("fc_ghz", FC_GHZ_N41))
        self.h_bs = float(channel_cfg.get("h_bs_m", H_BS_M))
        self.h_ut = float(channel_cfg.get("h_ut_m", H_UT_M))
        self.sensitivity_threshold_rsrp = float(
            channel_cfg.get("sensitivity_threshold_rsrp_dbm", SENSITIVITY_THRESHOLD_DEFAULT)
        )

        self._server_sock: Optional[socket.socket] = None
        self._running = False
        self._accept_thread: Optional[threading.Thread] = None

        # Connected entities: entity_id -> {"sock": sock, "type": str, "pci": int, "position": (x, y)}
        self._entities: Dict[str, Dict[str, Any]] = {}
        # Mapping PCI -> gNB/eNB entity_id
        self._pci_to_gnb: Dict[int, str] = {}
        # Mapping socket -> entity_id
        self._sock_to_entity: Dict[socket.socket, str] = {}
        self._send_queues: Dict[socket.socket, queue.Queue] = {}
        self._send_threads: Dict[socket.socket, threading.Thread] = {}
        self._dropped_count: Dict[str, int] = {}
        self._lock = threading.Lock()

        # PRACH contention tracking: (pci, slot, preamble_index) -> list of ue_id
        self._prach_records: Dict[Tuple[int, int, int], List[str]] = {}
        # Cached RAR per RACH occasion (pci, slot, rapid) during ra-ResponseWindow
        self._rar_cache: Dict[Tuple[int, int, int], dict] = {}
        self._prach_expiry_handles: Dict[Tuple[int, int, int], Any] = {}
        self.ra_response_window_ms: int = int(
            self.config.get("rach", {}).get("ra_response_window_ms", 10)
        )
        # Mapping (pci, tc_rnti) -> list of ue_id that received this RAR
        self._tc_rnti_to_ues: Dict[Tuple[int, int], List[str]] = {}

    def _load_config(self, path: str) -> dict:
        path = resolve_config_path(path)
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    return yaml.safe_load(f) or {}
            except Exception as e:
                logger.warning(f"Failed to parse {path}: {e}, using defaults")
        return {
            "channel": {
                "fc_ghz": FC_GHZ_N41,
                "h_bs_m": H_BS_M,
                "h_ut_m": H_UT_M,
                "sensitivity_threshold_rsrp_dbm": SENSITIVITY_THRESHOLD_DEFAULT,
                "noise_figure_db": 7.0,
                "load": 1.0,
                "shadowing": {
                    "enabled": False,
                    "sigma_los_db": 4.0,
                    "sigma_nlos_db": 6.0,
                    "seed": 20261031,
                },
            },
            "cells": {
                "gnb1": {"pci": 1, "position": [0.0, 0.0], "p_tx_dbm": 46.0},
                "gnb2": {"pci": 2, "position": [1200.0, 0.0], "p_tx_dbm": 46.0},
            },
        }

    def _send_worker(self, sock: socket.socket, q: queue.Queue, addr: Tuple[str, int]) -> None:
        while self._running:
            try:
                msg = q.get(timeout=0.2)
            except queue.Empty:
                continue
            if msg is None:
                break
            try:
                send_framed_msg(sock, msg)
            except Exception as e:
                logger.debug(f"Send error to {addr}: {e}, closing socket")
                try:
                    sock.close()
                except OSError:
                    pass
                break

    def _enqueue_msg(self, sock: socket.socket, msg: dict, entity_id: Optional[str] = None) -> None:
        q = self._send_queues.get(sock)
        if q is not None:
            try:
                q.put_nowait(msg)
            except queue.Full:
                eid = entity_id or self._sock_to_entity.get(sock, "unknown")
                self._dropped_count[eid] = self._dropped_count.get(eid, 0) + 1
                logger.warning(f"Send queue full for {eid}, closing hung connection")
                try:
                    sock.close()
                except OSError:
                    pass

    def start(self) -> None:
        """Start listening on Air TCP port."""
        self._server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._server_sock.bind((self.host, self.port))
        self._server_sock.listen(20)
        self._running = True

        self._accept_thread = threading.Thread(
            target=self._accept_loop, name="Air-Accept", daemon=True
        )
        self._accept_thread.start()
        logger.info(f"AirProcess started listening on {self.host}:{self.port}")

    def stop(self) -> None:
        """Stop Air process and close all connections."""
        self._running = False
        if self._server_sock:
            try:
                self._server_sock.close()
            except OSError:
                pass
            self._server_sock = None

        for sock, q in list(self._send_queues.items()):
            try:
                q.put_nowait(None)
            except Exception:
                pass
        for t in list(self._send_threads.values()):
            if t.is_alive():
                t.join(timeout=0.5)
        self._send_queues.clear()
        self._send_threads.clear()

        with self._lock:
            for entity in list(self._entities.values()):
                sock = entity.get("sock")
                if sock:
                    try:
                        sock.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
                    try:
                        sock.close()
                    except OSError:
                        pass
            self._entities.clear()
            self._sock_to_entity.clear()
            self._pci_to_gnb.clear()
            self._prach_records.clear()
            self._rar_cache.clear()
            if self.clock is not None and hasattr(self.clock, "cancel"):
                for h in list(self._prach_expiry_handles.values()):
                    try:
                        self.clock.cancel(h)
                    except Exception:
                        pass
            self._prach_expiry_handles.clear()
            self._tc_rnti_to_ues.clear()

        if self._accept_thread and self._accept_thread.is_alive():
            self._accept_thread.join(timeout=1.0)
        logger.info("AirProcess stopped")

    def has_messages_in_flight(self) -> bool:
        """Check if any message is currently queued or in transit in AirProcess."""
        with self._lock:
            # 1. Any message queued for transmission to any entity
            if any(not q.empty() for q in list(self._send_queues.values())):
                return True
            # 2. Any active PRACH occasion waiting for gNB to respond with RAR
            for key in self._prach_records:
                if key not in self._rar_cache:
                    return True
            return False

    def _accept_loop(self) -> None:
        while self._running:
            try:
                sock, addr = self._server_sock.accept()
                try:
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDTIMEO, 500)
                except OSError:
                    pass

                q: queue.Queue = queue.Queue(maxsize=64)
                self._send_queues[sock] = q
                sender_t = threading.Thread(
                    target=self._send_worker,
                    args=(sock, q, addr),
                    name=f"Air-Sender-{addr}",
                    daemon=True,
                )
                self._send_threads[sock] = sender_t
                sender_t.start()

                t = threading.Thread(
                    target=self._client_handler,
                    args=(sock, addr),
                    daemon=True,
                )
                t.start()
            except (OSError, ValueError):
                break

    def _client_handler(self, sock: socket.socket, addr: Tuple[str, int]) -> None:
        while self._running:
            msg = recv_framed_msg(sock)
            if msg is None:
                break
            if not isinstance(msg, dict):
                logger.warning(f"Dropping non-dict frame from {addr}")
                continue
            try:
                self._handle_message(sock, msg)
            except Exception as e:
                logger.warning(f"Error handling message from {addr}: {e}")

        # Cleanup on disconnect
        q = self._send_queues.pop(sock, None)
        if q is not None:
            try:
                q.put_nowait(None)
            except Exception:
                pass
        self._send_threads.pop(sock, None)

        with self._lock:
            entity_id = self._sock_to_entity.pop(sock, None)
            if entity_id:
                curr = self._entities.get(entity_id)
                if curr and curr.get("sock") is sock:
                    self._entities.pop(entity_id, None)
                    pci = curr.get("pci")
                    if pci in self._pci_to_gnb and self._pci_to_gnb[pci] == entity_id:
                        self._pci_to_gnb.pop(pci, None)
        try:
            sock.close()
        except OSError:
            pass

    def _handle_message(self, sock: socket.socket, msg: dict) -> None:
        msg_type = msg.get("msg_type")

        if msg_type == "REGISTER":
            self._handle_register(sock, msg)
            return

        sender_id = self._sock_to_entity.get(sock)
        if not sender_id:
            logger.warning("Dropping message from unregistered connection")
            return

        sender_info = self._entities.get(sender_id, {})
        sender_type = sender_info.get("type")

        if msg_type == "UPDATE_POSITION":
            self._handle_update_position(sock, msg)
        elif msg_type in ("UPDATE_CELL", "UPDATE_PCI"):
            self._handle_update_pci(sock, msg)
        elif msg_type == "UPDATE_SECONDARY_PCI":
            self._handle_update_secondary_pci(sock, msg)
        elif msg_type == "UPDATE_SECONDARY_PCI":
            self._handle_update_secondary_pci(sock, msg)
        elif msg_type in ("BROADCAST", "PCCH_PAGING"):
            if sender_type not in ("gnb", "enb"):
                logger.warning(f"Rejecting {msg_type} from non-base-station {sender_id}")
                return
            msg["source_id"] = sender_id
            self._handle_broadcast(msg)
        elif msg_type == "PRACH_MSG1":
            if sender_type != "ue":
                logger.warning(f"Rejecting PRACH_MSG1 from non-UE {sender_id}")
                return
            self._handle_prach_msg1(sock, msg)
        elif msg_type == "RAR_MSG2":
            if sender_type not in ("gnb", "enb"):
                logger.warning(f"Rejecting RAR_MSG2 from non-base-station {sender_id}")
                return
            self._handle_rar_msg2(sock, msg)
        elif msg_type == "MSG3_RRC_SETUP_REQ":
            if sender_type != "ue":
                logger.warning(f"Rejecting MSG3_RRC_SETUP_REQ from non-UE {sender_id}")
                return
            msg["ue_id"] = sender_id
            self._handle_msg3(msg)
        elif msg_type in ("MSG4_RRC_SETUP", "MSG4_RRC_REJECT", "MSG4_RRC_RESUME", "MSG4_RRC_REESTABLISHMENT"):
            if sender_type not in ("gnb", "enb"):
                logger.warning(f"Rejecting {msg_type} from non-base-station {sender_id}")
                return
            self._handle_msg4(msg)
        elif msg_type == "UL_DCCH_MESSAGE":
            if sender_type != "ue":
                logger.warning(f"Rejecting UL_DCCH_MESSAGE from non-UE {sender_id}")
                return
            # ue_id và pci do Air ghi theo thực thể gửi
            msg["ue_id"] = sender_id
            msg["pci"] = pci = sender_info.get("pci")
            gnb_id = self._pci_to_gnb.get(pci)
            if gnb_id and gnb_id in self._entities:
                self._enqueue_msg(self._entities[gnb_id]["sock"], msg, gnb_id)
        elif msg_type in ("DL_DCCH", "DL_DCCH_MESSAGE"):
            if sender_type not in ("gnb", "enb"):
                logger.warning(f"Rejecting {msg_type} from non-base-station {sender_id}")
                return
            # pci lấy theo trạm gửi, không tin trường pci trong bản tin
            msg["pci"] = pci = sender_info.get("pci")
            ue_id = msg.get("ue_id")
            target_ue = None
            if ue_id and ue_id in self._entities:
                ue_info = self._entities[ue_id]
                if ue_info.get("type") == "ue" and ue_info.get("pci") == pci:
                    target_ue = ue_id
                else:
                    logger.warning(
                        f"DL_DCCH discarded: ue_id {ue_id} type={ue_info.get('type')} pci={ue_info.get('pci')} mismatch with sender pci {pci}"
                    )
            else:
                logger.warning(f"DL_DCCH discarded: missing or unknown ue_id {ue_id}")
            if target_ue and target_ue in self._entities:
                self._enqueue_msg(self._entities[target_ue]["sock"], msg, target_ue)
        elif msg_type == "UL_DRB_MESSAGE":
            if sender_type != "ue":
                logger.warning(f"Rejecting UL_DRB_MESSAGE from non-UE {sender_id}")
                return
            msg["ue_id"] = sender_id
            msg["pci"] = pci = sender_info.get("pci")
            gnb_id = self._pci_to_gnb.get(pci)
            if gnb_id and gnb_id in self._entities:
                self._enqueue_msg(self._entities[gnb_id]["sock"], msg, gnb_id)
        elif msg_type in ("DL_DRB_MESSAGE", "DL_DATA"):
            if sender_type not in ("gnb", "enb"):
                logger.warning(f"Rejecting {msg_type} from non-base-station {sender_id}")
                return
            msg["pci"] = pci = sender_info.get("pci")
            ue_id = msg.get("ue_id")
            if not ue_id:
                logger.warning(f"AirProcess: Dropping {msg_type} missing ue_id from {sender_id}")
                return
            target_ue = None
            with self._lock:
                if ue_id in self._entities:
                    ue_info = self._entities[ue_id]
                    if ue_info.get("type") == "ue" and (
                        ue_info.get("pci") == pci
                        or ue_info.get("secondary_pci") == pci
                    ):
                        target_ue = ue_id
            if target_ue and target_ue in self._entities:
                self._enqueue_msg(self._entities[target_ue]["sock"], msg, target_ue)
        elif msg_type == "UNICAST":
            msg["source_id"] = sender_id
            self._handle_unicast(msg)
        else:
            logger.warning(f"Unknown message type received by Air: {msg_type}")

    def _handle_register(self, sock: socket.socket, msg: dict) -> None:
        entity_id = msg.get("entity_id")
        if not entity_id or not isinstance(entity_id, str) or len(entity_id) > 64:
            logger.warning(f"REGISTER invalid entity_id: {entity_id}")
            return

        entity_type = msg.get("entity_type", "ue")
        if entity_type not in ("gnb", "enb", "ue"):
            logger.warning(f"REGISTER invalid entity_type: {entity_type}")
            return

        pci = int(msg.get("pci", 1))

        pos = msg.get("position")
        if pos is None:
            cells = self.config.get("cells", {})
            if entity_id in cells:
                pos = cells[entity_id].get("position", [0.0, 0.0])
            else:
                pos = [0.0, 0.0]
                for c_id, c_data in cells.items():
                    if c_data.get("pci") == pci:
                        pos = c_data.get("position", [0.0, 0.0])
                        break

        with self._lock:
            self._entities[entity_id] = {
                "sock": sock,
                "type": entity_type,
                "pci": pci,
                "position": (float(pos[0]), float(pos[1])),
            }
            self._sock_to_entity[sock] = entity_id
            if entity_type in ("gnb", "enb"):
                self._pci_to_gnb[pci] = entity_id
        logger.debug(f"Registered {entity_type} {entity_id} at pos {pos}")

    def _handle_update_position(self, sock: socket.socket, msg: dict) -> None:
        entity_id = self._sock_to_entity.get(sock) or msg.get("entity_id") or msg.get("ue_id")
        pos = msg.get("position")
        if not pos or len(pos) < 2:
            return
        with self._lock:
            if entity_id in self._entities:
                self._entities[entity_id]["position"] = (float(pos[0]), float(pos[1]))
                logger.debug(f"Updated position of {entity_id} to {pos}")

    def _handle_update_pci(self, sock: socket.socket, msg: dict) -> None:
        entity_id = self._sock_to_entity.get(sock) or msg.get("entity_id")
        pci = msg.get("pci")
        if pci is None:
            return
        with self._lock:
            if entity_id in self._entities:
                self._entities[entity_id]["pci"] = int(pci)
                logger.debug(f"Updated PCI of {entity_id} to {pci}")

    def _handle_update_secondary_pci(self, sock: socket.socket, msg: dict) -> None:
        entity_id = self._sock_to_entity.get(sock) or msg.get("entity_id")
        pci = msg.get("secondary_pci")
        with self._lock:
            if entity_id in self._entities:
                self._entities[entity_id]["secondary_pci"] = int(pci) if pci is not None else None
                logger.debug(f"Updated secondary_pci of {entity_id} to {pci}")

    def _handle_broadcast(self, msg: dict) -> None:
        """Distribute broadcast message to UEs whose RSRP >= sensitivity threshold."""
        source_id = msg.get("source_id", "gnb1")
        pci = int(msg.get("pci", 1))

        cell_cfg = self.config.get("cells", {}).get(source_id)
        if not cell_cfg:
            for c_id, c_data in self.config.get("cells", {}).items():
                if c_data.get("pci") == pci:
                    cell_cfg = c_data
                    break
        if not cell_cfg:
            cell_cfg = {}

        cell_fc = float(cell_cfg.get("fc_ghz", self.fc_ghz))
        cell_prb = int(cell_cfg.get("prb", 273))
        cell_n_re = cell_prb * 12
        cell_p_tx = float(cell_cfg.get("p_tx_dbm", P_TX_DBM_DEFAULT))

        to_send = []
        with self._lock:
            src_info = self._entities.get(source_id)
            if not src_info or "position" not in src_info:
                gnb_pos = tuple(cell_cfg.get("position", [0.0, 0.0]))
            else:
                gnb_pos = src_info["position"]

            for ue_id, ue_info in self._entities.items():
                if ue_info["type"] != "ue":
                    continue

                ue_pos = ue_info["position"]
                d2d_m = math.hypot(ue_pos[0] - gnb_pos[0], ue_pos[1] - gnb_pos[1])
                d2d_m = max(d2d_m, 10.0)

                rsrp_dbm = compute_rsrp(
                    d2d_m=d2d_m,
                    p_tx_dbm=cell_p_tx,
                    n_re=cell_n_re,
                    fc_ghz=cell_fc,
                    h_bs=self.h_bs,
                    h_ut=self.h_ut,
                )

                if is_signal_detectable(rsrp_dbm, self.sensitivity_threshold_rsrp):
                    deliver_msg = dict(msg)
                    deliver_msg["rsrp_dbm"] = round(rsrp_dbm, 2)
                    deliver_msg["d2d_m"] = round(d2d_m, 2)
                    deliver_msg["target_ue"] = ue_id
                    deliver_msg["ue_position"] = [float(ue_pos[0]), float(ue_pos[1])]
                    to_send.append((ue_info["sock"], deliver_msg))
                else:
                    logger.debug(
                        f"Broadcast dropped for {ue_id}: RSRP {rsrp_dbm:.2f} dBm < "
                        f"threshold {self.sensitivity_threshold_rsrp:.2f} dBm"
                    )

        for sock, m in to_send:
            self._enqueue_msg(sock, m, m.get("target_ue"))

    def _schedule_prach_record_expiry(self, key: Tuple[int, int, int]) -> None:
        """Schedule cleanup of (pci, slot, preamble) at the end of ra-ResponseWindow in virtual time."""
        if self.clock is None or not hasattr(self.clock, "call_at") or not hasattr(self.clock, "now_ms"):
            return
        if key in self._prach_expiry_handles:
            return
        deadline = int(self.clock.now_ms()) + self.ra_response_window_ms
        self._prach_expiry_handles[key] = self.clock.call_at(
            deadline,
            lambda k=key: self._expire_prach_record(k),
        )

    def _extend_prach_record_expiry(self, key: Tuple[int, int, int]) -> None:
        """Extend cleanup deadline of key to now + ra_response_window_ms."""
        if self.clock is None or not hasattr(self.clock, "call_at") or not hasattr(self.clock, "now_ms"):
            return
        old_h = self._prach_expiry_handles.pop(key, None)
        if old_h is not None and hasattr(self.clock, "cancel"):
            try:
                self.clock.cancel(old_h)
            except Exception:
                pass
        deadline = int(self.clock.now_ms()) + self.ra_response_window_ms
        self._prach_expiry_handles[key] = self.clock.call_at(
            deadline,
            lambda k=key: self._expire_prach_record(k),
        )

    def _expire_prach_record(self, key: Tuple[int, int, int]) -> None:
        """Remove expired RACH occasion record after ra-ResponseWindow (T02b-6 / P35)."""
        with self._lock:
            self._prach_records.pop(key, None)
            self._rar_cache.pop(key, None)
            self._prach_expiry_handles.pop(key, None)

    def _handle_prach_msg1(self, sock: socket.socket, msg: dict) -> None:
        """Handle Msg1 PRACH Preamble transmission and track contention."""
        ue_id = self._sock_to_entity.get(sock) or msg.get("ue_id")
        pci = int(msg.get("pci", 1))
        preamble_idx = int(msg.get("preamble_index", 0))

        if self.clock is not None and hasattr(self.clock, "now_ms"):
            slot = int(self.clock.now_ms() // 1)
        else:
            slot = int(msg.get("slot", 0))

        msg["slot"] = slot
        msg["ue_id"] = ue_id

        key = (pci, slot, preamble_idx)
        with self._lock:
            if key not in self._prach_records:
                self._prach_records[key] = []
            self._prach_records[key].append(ue_id)
            self._schedule_prach_record_expiry(key)

            gnb_id = self._pci_to_gnb.get(pci)
            if gnb_id and gnb_id in self._entities:
                gnb_sock = self._entities[gnb_id]["sock"]
                to_send = (gnb_sock, msg)
            else:
                to_send = None

            cached_rar = self._rar_cache.get(key)
            if cached_rar is not None:
                to_send = None
                tc_rnti = cached_rar.get("tc_rnti")
                if tc_rnti is not None:
                    rnti_key = (pci, int(tc_rnti))
                    ues = self._tc_rnti_to_ues.setdefault(rnti_key, [])
                    if ue_id not in ues:
                        ues.append(ue_id)
                replay_rar = (sock, dict(cached_rar))
            else:
                replay_rar = None

        if replay_rar is not None:
            self._enqueue_msg(replay_rar[0], replay_rar[1], ue_id)
        elif to_send:
            self._enqueue_msg(to_send[0], to_send[1], gnb_id)

    def _handle_rar_msg2(self, sock: socket.socket, msg: dict) -> None:
        """Handle Msg2 RAR from gNB and deliver to all contending UEs."""
        pci = int(msg.get("pci", 1))
        slot = int(msg.get("slot", 0))
        rapid = int(msg.get("rapid", 0))
        tc_rnti = msg.get("tc_rnti")

        key = (pci, slot, rapid)
        to_send = []
        expire_now = False
        with self._lock:
            if key in self._rar_cache:
                return
            if key not in self._prach_records:
                logger.warning(
                    "AirProcess: Dropping RAR for expired or unknown RACH occasion (pci=%d, slot=%d, rapid=%d)",
                    pci, slot, rapid,
                )
                return
            contending_ues = self._prach_records.get(key, [])
            if tc_rnti is not None:
                self._tc_rnti_to_ues[(pci, int(tc_rnti))] = list(contending_ues)

            for ue_id in contending_ues:
                if ue_id in self._entities:
                    ue_sock = self._entities[ue_id]["sock"]
                    to_send.append((ue_sock, msg))

            if self.clock is not None and hasattr(self.clock, "call_at"):
                self._rar_cache[key] = dict(msg)
                self._extend_prach_record_expiry(key)
            else:
                expire_now = True

        if expire_now:
            self._expire_prach_record(key)

        for s, m in to_send:
            self._enqueue_msg(s, m)

    def _handle_msg3(self, msg: dict) -> None:
        """Handle Msg3 RRCSetupRequest and forward to gNB."""
        pci = int(msg.get("pci", 1))
        to_send = None
        with self._lock:
            gnb_id = self._pci_to_gnb.get(pci)
            if gnb_id and gnb_id in self._entities:
                gnb_sock = self._entities[gnb_id]["sock"]
                to_send = (gnb_sock, msg)

        if to_send:
            self._enqueue_msg(to_send[0], to_send[1], gnb_id)

    def _handle_msg4(self, msg: dict) -> None:
        """Handle Msg4 RRCSetup with Contention Resolution Identity and deliver to contending UEs."""
        pci = int(msg.get("pci", 1))
        tc_rnti = msg.get("tc_rnti")

        to_send = []
        with self._lock:
            target_ues = None
            if tc_rnti is not None:
                target_ues = self._tc_rnti_to_ues.pop((pci, int(tc_rnti)), None)

            if target_ues is not None:
                for ue_id in target_ues:
                    if ue_id in self._entities and self._entities[ue_id]["pci"] == pci:
                        to_send.append((self._entities[ue_id]["sock"], msg))
            else:
                for ue_id, ue_info in self._entities.items():
                    if ue_info["type"] == "ue" and ue_info["pci"] == pci:
                        to_send.append((ue_info["sock"], msg))

        for sock, m in to_send:
            self._enqueue_msg(sock, m)

    def _handle_unicast(self, msg: dict) -> None:
        """Route direct unicast message to target entity."""
        target_id = msg.get("target_id")
        to_send = None
        with self._lock:
            target_info = self._entities.get(target_id)
            if target_info:
                to_send = (target_info["sock"], msg)

        if to_send:
            self._enqueue_msg(to_send[0], to_send[1], target_id)




class AirClient:

    """Helper client for connecting an NF or UE to the Air process."""

    def __init__(
        self,
        entity_id: str,
        entity_type: str = "ue",
        air_host: str = "127.0.0.1",
        air_port: int = 38400,
        pci: int = 1,
        position: Optional[Tuple[float, float]] = None,
        local_clock: Optional[LocalClock] = None,
    ) -> None:
        self.entity_id = entity_id
        self.entity_type = entity_type
        self.air_host = air_host
        self.air_port = air_port
        self.pci = pci
        self.position = position
        self.local_clock = local_clock or LocalClock()

        self.sock: Optional[socket.socket] = None
        self._running = False
        self._recv_thread: Optional[threading.Thread] = None
        self.on_message_callback: Optional[Callable[[dict], None]] = None
        self.on_close_callbacks: List[Callable[[], None]] = []

    def connect(self) -> None:
        """Connect to Air process and register."""
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.settimeout(0.05)
            sock.connect((self.air_host, self.air_port))
            sock.settimeout(None)
            self.sock = sock
            self._running = True

            reg_msg = {
                "msg_type": "REGISTER",
                "entity_id": self.entity_id,
                "entity_type": self.entity_type,
                "pci": self.pci,
            }
            if self.position is not None:
                reg_msg["position"] = [self.position[0], self.position[1]]

            send_framed_msg(self.sock, reg_msg)

            self._recv_thread = threading.Thread(
                target=self._recv_loop, name=f"AirClient-{self.entity_id}", daemon=True
            )
            self._recv_thread.start()
        except Exception:
            try:
                sock.close()
            except OSError:
                pass
            self.sock = None
            self._running = False
            raise

    def send(self, msg: dict) -> None:
        """Send framed message to Air."""
        if self.sock is None:
            raise ConnectionError("AirClient is not connected")
        send_framed_msg(self.sock, msg)

    def update_position(self, x: float, y: float) -> None:
        """Update UE position in Air medium."""
        self.position = (x, y)
        self.send({
            "msg_type": "UPDATE_POSITION",
            "entity_id": self.entity_id,
            "position": [x, y],
        })

    def update_pci(self, pci: int) -> None:
        """Update UE serving PCI in Air medium."""
        self.pci = pci
        self.send({
            "msg_type": "UPDATE_PCI",
            "entity_id": self.entity_id,
            "pci": pci,
        })

    def update_secondary_pci(self, secondary_pci: Optional[int]) -> None:
        """Update UE SCG secondary PCI in Air medium for EN-DC."""
        self.send({
            "msg_type": "UPDATE_SECONDARY_PCI",
            "entity_id": self.entity_id,
            "secondary_pci": secondary_pci,
        })

    def send_ul_drb(self, drb_id: int, pdu_session_id: int, pdu_bytes: bytes, c_rnti: int = 1) -> None:
        """Send uplink DRB user plane data frame to serving gNB via Air."""
        self.send({
            "msg_type": "UL_DRB_MESSAGE",
            "c_rnti": c_rnti,
            "drb_id": drb_id,
            "pdu_session_id": pdu_session_id,
            "pdu": pdu_bytes.hex() if isinstance(pdu_bytes, (bytes, bytearray)) else pdu_bytes,
        })

    def send_dl_drb(self, ue_id: str, c_rnti: int, drb_id: int, pdu_session_id: int, pdu_bytes: bytes) -> None:
        """Send downlink DRB user plane data frame to target UE via Air."""
        self.send({
            "msg_type": "DL_DRB_MESSAGE",
            "ue_id": ue_id,
            "c_rnti": c_rnti,
            "drb_id": drb_id,
            "pdu_session_id": pdu_session_id,
            "pdu": pdu_bytes.hex() if isinstance(pdu_bytes, (bytes, bytearray)) else pdu_bytes,
        })

    def _recv_loop(self) -> None:
        while self._running and self.sock:
            try:
                msg = recv_framed_msg(self.sock)
            except Exception:
                break
            if msg is None:
                break
            if self.on_message_callback:
                try:
                    self.on_message_callback(msg)
                except Exception:
                    logger.exception(f"Error handling message in {self.entity_id}")

    def close(self) -> None:
        """Close client connection."""
        self._running = False
        if hasattr(self, "on_close_callbacks"):
            for cb in list(self.on_close_callbacks):
                try:
                    cb()
                except Exception:
                    pass
        if self.sock:
            try:
                self.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                self.sock.close()
            except OSError:
                pass
            self.sock = None
        if self._recv_thread and self._recv_thread.is_alive():
            self._recv_thread.join(timeout=1.0)
            self._recv_thread = None


class UeRachController:
    """UE RACH Controller implementing 4-step RACH, contention detection, and virtual clock backoff."""

    _shared_rng: Optional[random.Random] = None

    @classmethod
    def get_rng(cls, seed: int = 20261031) -> random.Random:
        if cls._shared_rng is None:
            cls._shared_rng = random.Random(seed)
        return cls._shared_rng

    @classmethod
    def reset_rng(cls, seed: int = 20261031) -> None:
        cls._shared_rng = random.Random(seed)

    def __init__(
        self,
        ue_id: str,
        air_client: Any,
        local_clock: LocalClock,
        pci: int = 1,
        seed: Optional[int] = None,
        config_path: Optional[str] = None,
    ) -> None:
        self.ue_id = ue_id
        self.air_client = air_client
        self.local_clock = local_clock
        self.pci = pci

        cfg_file = config_path or DEFAULT_CONFIG_PATH
        if config_path and not os.path.isabs(cfg_file):
            cfg_file = resolve_config_path(cfg_file)

        base_seed = 20261031
        ra_timer = 64
        ra_resp_window = 10
        preamble_max = 10
        if os.path.exists(cfg_file):
            try:
                with open(cfg_file, "r", encoding="utf-8") as f:
                    cfg = yaml.safe_load(f) or {}
                    rach_cfg = cfg.get("rach", {})
                    base_seed = int(rach_cfg.get("seed", 20261031))
                    ra_timer = int(rach_cfg.get("ra_contention_resolution_timer_ms", 64))
                    ra_resp_window = int(rach_cfg.get("ra_response_window_ms", 10))
                    preamble_max = int(rach_cfg.get("preamble_trans_max", 10))
            except Exception:
                pass

        if seed is not None:
            self._rng = random.Random(seed)
        else:
            ue_seed = base_seed ^ (zlib.crc32(self.ue_id.encode("utf-8")) & 0xFFFFFFFF)
            self._rng = random.Random(ue_seed)

        self.ra_contention_resolution_timer_ms: int = ra_timer
        self.ra_response_window_ms: int = ra_resp_window
        self.preamble_trans_max: int = preamble_max
        self.preamble_trans_counter: int = 1
        self.preamble_backoff_ms: int = 0
        self._has_rar_bi: bool = False

        self._rar_window_timer_handle: Optional[Any] = None
        self._contention_timer_handle: Optional[Any] = None

        self.ue_identity: Optional[str] = None
        self.tc_rnti: Optional[int] = None
        self.c_rnti: Optional[int] = None
        self.state: str = "IDLE"  # IDLE, WAIT_RAR, WAIT_MSG4, CONNECTED, BACKOFF, RA_PROBLEM
        self.contention_failed: bool = False
        self.had_contention_failure: bool = False
        self.rach_success: bool = False
        self.retransmissions: int = 0
        self.msg3_sdu: Optional[bytes] = None
        self.on_rach_success: Optional[Callable[[int, bytes], None]] = None
        self.on_rach_failure: Optional[Callable[..., None]] = None
        self.verify_ce_callback: Optional[Callable[[bytes], bool]] = None
        self.on_msg3_sent: Optional[Callable[[dict], None]] = None
        self.on_state_change: Optional[Callable[[str], None]] = None
        self.on_other_message: Optional[Callable[[dict], None]] = None
        self._lock = threading.RLock()

        self.air_client.on_message_callback = self._handle_incoming_message

    def _cancel_rar_window_timer(self) -> None:
        if self._rar_window_timer_handle is not None:
            try:
                self.local_clock.cancel(self._rar_window_timer_handle)
            except Exception:
                pass
            self._rar_window_timer_handle = None

    def _cancel_contention_timer(self) -> None:
        if self._contention_timer_handle is not None:
            try:
                self.local_clock.cancel(self._contention_timer_handle)
            except Exception:
                pass
            self._contention_timer_handle = None

    def start_rach(
        self,
        preamble_index: int = 23,
        slot: int = 0,
        ue_identity: Optional[str] = None,
        msg3_sdu: Optional[bytes] = None,
    ) -> None:
        """Initiate PRACH procedure (TS 38.321 §5.1.1).
        Resets transmission counter to 1, PREAMBLE_BACKOFF to 0 ms, and retransmissions to 0.
        """
        with self._lock:
            self.preamble_trans_counter = 1
            self.preamble_backoff_ms = 0
            self._has_rar_bi = False
            self.retransmissions = 0
            self.msg3_sdu = msg3_sdu
            self.ue_identity = ue_identity or (msg3_sdu[:6].hex() if msg3_sdu else f"ue_{self.ue_id}")
            self._transmit_msg1(preamble_index, slot)

    def _transmit_msg1(self, preamble_index: int, slot: int) -> None:
        """Transmit PRACH Msg1 and start ra-ResponseWindow (TS 38.321 §5.1.3)."""
        with self._lock:
            self.state = "WAIT_RAR"
            self.contention_failed = False
            self.rach_success = False
            self._cancel_rar_window_timer()
            self._cancel_contention_timer()

            if self.local_clock:
                self._rar_window_timer_handle = self.local_clock.call_later(
                    self.ra_response_window_ms,
                    self._on_rar_timeout,
                )

            msg1 = {
                "msg_type": "PRACH_MSG1",
                "ue_id": self.ue_id,
                "pci": self.pci,
                "preamble_index": preamble_index,
                "slot": slot,
            }
        cb_state = getattr(self, "on_state_change", None)
        if cb_state:
            cb_state("WAIT_RAR")
        self.air_client.send(msg1)

    def _on_rar_timeout(self) -> None:
        """Callback when ra-ResponseWindow expires."""
        with self._lock:
            if self.state != "WAIT_RAR":
                return
            self._rar_window_timer_handle = None
            self.contention_failed = True
            self.had_contention_failure = True
            self._start_backoff()

    def _on_contention_timeout(self) -> None:
        """Callback when ra-ContentionResolutionTimer expires."""
        with self._lock:
            if self.state != "WAIT_MSG4":
                return
            self._contention_timer_handle = None
            self.contention_failed = True
            self.had_contention_failure = True
            self._start_backoff()

    def _start_backoff(self) -> None:
        """Unified backoff initiation for all failure paths (TS 38.321 §5.1.4)."""
        self._cancel_rar_window_timer()
        self._cancel_contention_timer()

        self.preamble_trans_counter += 1
        self.retransmissions += 1
        if self.preamble_trans_counter > self.preamble_trans_max:
            logger.warning(f"{self.ue_id}: preambleTransMax ({self.preamble_trans_max}) exceeded -> RA_PROBLEM")
            self.state = "RA_PROBLEM"
            cb_state = getattr(self, "on_state_change", None)
            if cb_state:
                cb_state("RA_PROBLEM")
            on_fail = getattr(self, "on_rach_failure", None)
            if on_fail:
                on_fail("RA_PROBLEM")
            return

        self.state = "BACKOFF"
        cb_state = getattr(self, "on_state_change", None)
        if cb_state:
            cb_state("BACKOFF")

        backoff_ms = self.preamble_backoff_ms
        if isinstance(backoff_ms, (int, float)) and not isinstance(backoff_ms, bool) and backoff_ms > 0:
            backoff_ms = self._rng.randint(0, int(backoff_ms))
        else:
            backoff_ms = 0

        with self._lock:
            if self.local_clock:
                self.local_clock.call_later(
                    backoff_ms,
                    self._on_backoff_expired,
                )

    def reset(self) -> None:
        """Reset RACH controller to IDLE and cancel active timers."""
        with self._lock:
            self._cancel_rar_window_timer()
            self._cancel_contention_timer()
            self.state = "IDLE"

    def handle_incoming_message(self, msg: dict) -> None:
        """Public entrypoint for processing incoming Air messages."""
        self._handle_incoming_message(msg)

    def _handle_incoming_message(self, msg: dict) -> None:
        msg_type = msg.get("msg_type")

        # Bản tin RACH tới sai state bị bỏ tại MAC, không đẩy lên RRC (RAR thừa là chuyện thường).
        expected_state = {
            "RAR_MSG2": "WAIT_RAR",
            "MSG4_RRC_SETUP": "WAIT_MSG4",
            "MSG4_RRC_RESUME": "WAIT_MSG4",
            "MSG4_RRC_REESTABLISHMENT": "WAIT_MSG4",
            "MSG4_RRC_REJECT": "WAIT_MSG4",
        }.get(msg_type)
        if expected_state is not None and self.state != expected_state:
            logger.debug(
                f"UE {self.ue_id}: {msg_type} ignored in state {self.state} (expected {expected_state})"
            )
            return

        if msg_type == "RAR_MSG2":
            rx_pci = msg.get("pci")
            if rx_pci is not None and rx_pci != self.pci:
                return
            if msg.get("tc_rnti") is None:
                logger.warning(f"UE {self.ue_id}: RAR missing tc_rnti; ignoring")
                return

            with self._lock:
                self._cancel_rar_window_timer()
                self.tc_rnti = msg.get("tc_rnti")
                self.state = "WAIT_MSG4"

                bi = msg.get("bi")
                if isinstance(bi, int) and not isinstance(bi, bool) and 0 <= bi < len(BI_TABLE_MS):
                    self.preamble_backoff_ms = BI_TABLE_MS[bi]
                    self._has_rar_bi = True
                else:
                    if bi is not None:
                        logger.warning(f"Invalid bi {bi} in RAR, setting PREAMBLE_BACKOFF to 0")
                    self.preamble_backoff_ms = 0
                    self._has_rar_bi = False

                self._cancel_contention_timer()
                if self.local_clock:
                    self._contention_timer_handle = self.local_clock.call_later(
                        self.ra_contention_resolution_timer_ms,
                        self._on_contention_timeout,
                    )

                msg3 = {
                    "msg_type": "MSG3_RRC_SETUP_REQ",
                    "ue_id": self.ue_id,
                    "pci": self.pci,
                    "tc_rnti": self.tc_rnti,
                    "ue_identity": self.ue_identity,
                    "establishment_cause": "mo-Signalling",
                }
                if self.msg3_sdu:
                    msg3["raw_hex"] = self.msg3_sdu.hex()
            cb_state = getattr(self, "on_state_change", None)
            if cb_state:
                cb_state("WAIT_MSG4")
            cb_msg3 = getattr(self, "on_msg3_sent", None)
            if cb_msg3:
                cb_msg3(msg3)
            self.air_client.send(msg3)

        elif msg_type == "MSG4_RRC_REJECT":
            rx_tc_rnti = msg.get("tc_rnti")
            if rx_tc_rnti is None:
                return
            if self.tc_rnti is not None and rx_tc_rnti != self.tc_rnti:
                return
            self._cancel_contention_timer()
            with self._lock:
                self.state = "IDLE"
            on_fail = getattr(self, "on_rach_failure", None)
            if on_fail:
                raw_sdu = b""
                if msg.get("raw_hex"):
                    try:
                        raw_sdu = bytes.fromhex(msg["raw_hex"])
                    except Exception:
                        pass
                on_fail("RRCReject", raw_sdu, msg.get("wait_time_s", 2))

        elif msg_type in ("MSG4_RRC_SETUP", "MSG4_RRC_RESUME", "MSG4_RRC_REESTABLISHMENT"):
            rx_tc_rnti = msg.get("tc_rnti")
            with self._lock:
                if self.state != "WAIT_MSG4":
                    return
                if rx_tc_rnti is None:
                    return
                if self.tc_rnti is not None and rx_tc_rnti != self.tc_rnti:
                    return
                self._cancel_contention_timer()
                rx_contention_id = msg.get("contention_resolution_id")

            ce_bytes = None
            setup_bytes = None
            mac_pdu_hex = msg.get("mac_pdu")
            if mac_pdu_hex:
                try:
                    from emu5g.rrc.nr_rrc_ccch import parse_mac_dl_sch_pdu
                    ce_bytes, setup_bytes = parse_mac_dl_sch_pdu(bytes.fromhex(mac_pdu_hex))
                except Exception as e:
                    logger.warning(f"Malformed MAC PDU in Msg4: {e}")

            if not ce_bytes:
                mac_ce_dict = msg.get("mac_ce")
                ce_hex = None
                if isinstance(mac_ce_dict, dict):
                    ce_hex = mac_ce_dict.get("raw_hex")
                if not ce_hex:
                    ce_hex = msg.get("contention_resolution_id")
                if ce_hex:
                    try:
                        ce_b = bytes.fromhex(ce_hex)
                        if len(ce_b) == 7 and ce_b[0] == 0x3E:
                            ce_b = ce_b[1:]
                        ce_bytes = ce_b
                    except Exception:
                        pass

            if not setup_bytes and msg.get("raw_hex"):
                try:
                    setup_bytes = bytes.fromhex(msg["raw_hex"])
                except Exception:
                    pass

            matched = False
            verify_cb = getattr(self, "verify_ce_callback", None)
            if verify_cb is not None:
                matched = verify_cb(ce_bytes)
            elif ce_bytes and self.msg3_sdu:
                from emu5g.rrc.nr_rrc_ccch import verify_contention_resolution_ce
                matched = verify_contention_resolution_ce(ce_bytes, self.msg3_sdu)
            elif rx_contention_id and self.ue_identity:
                matched = (rx_contention_id == self.ue_identity)

            if matched:
                with self._lock:
                    if self.state != "WAIT_MSG4":
                        return
                    self.rach_success = True
                    self.c_rnti = self.tc_rnti
                    self.state = "CONNECTED"
                cb_state = getattr(self, "on_state_change", None)
                if cb_state:
                    cb_state("CONNECTED")
                on_succ = getattr(self, "on_rach_success", None)
                if on_succ and self.c_rnti is not None:
                    on_succ(self.c_rnti, setup_bytes or b"")
            else:
                with self._lock:
                    if self.state != "WAIT_MSG4":
                        return
                    self.contention_failed = True
                    self.had_contention_failure = True
                    self.state = "BACKOFF"
                on_fail = getattr(self, "on_rach_failure", None)
                if on_fail:
                    on_fail("contention_mismatch")
                self._start_backoff()
        else:
            cb_other = getattr(self, "on_other_message", None)
            if cb_other is not None:
                cb_other(msg)

    def _on_backoff_expired(self) -> None:
        """Callback triggered when virtual backoff timer expires."""
        if self.state == "BACKOFF":
            logger.info(f"{self.ue_id}: Backoff timer expired, retransmitting PRACH Msg1")
            new_preamble = self._rng.randint(0, 63)
            slot_ms = 1
            current_ms = self.local_clock.now_ms() if self.local_clock else 0
            slot = int(current_ms // slot_ms)
            self._transmit_msg1(preamble_index=new_preamble, slot=slot)
