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
import socket
import struct
import threading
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
    ) -> None:
        self.host = host
        self.port = port
        self.clock = clock
        self.config_path = config_path

        # Load radio configuration
        self.config = self._load_config(config_path)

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

        # Connected entities: entity_id -> {"sock": sock, "type": str, "pci": int, "pos": (x, y)}
        self._entities: Dict[str, Dict[str, Any]] = {}
        # Mapping PCI -> gNB entity_id
        self._pci_to_gnb: Dict[int, str] = {}
        # Mapping socket -> entity_id
        self._sock_to_entity: Dict[socket.socket, str] = {}
        self._lock = threading.Lock()

        # PRACH contention tracking: (pci, slot, preamble_index) -> list of ue_id
        self._prach_records: Dict[Tuple[int, int, int], List[str]] = {}
        # Msg3 contention resolution tracking: (pci, tc_rnti) -> winning ue_identity
        self._contention_resolutions: Dict[Tuple[int, int], str] = {}

    def _load_config(self, path: str) -> dict:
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
            },
            "cells": {
                "gnb1": {"pci": 1, "position": [0.0, 0.0], "p_tx_dbm": 46.0},
                "gnb2": {"pci": 2, "position": [1200.0, 0.0], "p_tx_dbm": 46.0},
            },
        }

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

        with self._lock:
            for entity in list(self._entities.values()):
                sock = entity.get("sock")
                if sock:
                    try:
                        sock.close()
                    except OSError:
                        pass
            self._entities.clear()
            self._sock_to_entity.clear()
            self._pci_to_gnb.clear()

        if self._accept_thread and self._accept_thread.is_alive():
            self._accept_thread.join(timeout=1.0)
        logger.info("AirProcess stopped")

    def _accept_loop(self) -> None:
        while self._running:
            try:
                sock, addr = self._server_sock.accept()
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
            self._handle_message(sock, msg)

        # Cleanup on disconnect
        with self._lock:
            entity_id = self._sock_to_entity.pop(sock, None)
            if entity_id:
                self._entities.pop(entity_id, None)
        try:
            sock.close()
        except OSError:
            pass

    def _handle_message(self, sock: socket.socket, msg: dict) -> None:
        msg_type = msg.get("msg_type")

        if msg_type == "REGISTER":
            self._handle_register(sock, msg)
        elif msg_type == "UPDATE_POSITION":
            self._handle_update_position(msg)
        elif msg_type == "BROADCAST":
            self._handle_broadcast(msg)
        elif msg_type == "PRACH_MSG1":
            self._handle_prach_msg1(msg)
        elif msg_type == "RAR_MSG2":
            self._handle_rar_msg2(msg)
        elif msg_type == "MSG3_RRC_SETUP_REQ":
            self._handle_msg3(msg)
        elif msg_type == "MSG4_RRC_SETUP":
            self._handle_msg4(msg)
        elif msg_type == "UNICAST":
            self._handle_unicast(msg)
        else:
            logger.warning(f"Unknown message type received by Air: {msg_type}")

    def _handle_register(self, sock: socket.socket, msg: dict) -> None:
        entity_id = msg["entity_id"]
        entity_type = msg.get("entity_type", "ue")  # "gnb" | "enb" | "ue"
        pci = msg.get("pci", 1)

        # Extract position from message or fallback to radio_config
        pos = msg.get("position")
        if pos is None:
            cells = self.config.get("cells", {})
            if entity_id in cells:
                pos = cells[entity_id].get("position", [0.0, 0.0])
            else:
                pos = [0.0, 0.0]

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

    def _handle_update_position(self, msg: dict) -> None:
        entity_id = msg["entity_id"]
        pos = msg["position"]
        with self._lock:
            if entity_id in self._entities:
                self._entities[entity_id]["position"] = (float(pos[0]), float(pos[1]))
                logger.debug(f"Updated position of {entity_id} to {pos}")

    def _handle_broadcast(self, msg: dict) -> None:
        """Distribute broadcast message to UEs whose RSRP >= sensitivity threshold."""
        source_id = msg.get("source_id", "gnb1")
        pci = msg.get("pci", 1)

        with self._lock:
            src_info = self._entities.get(source_id)
            if not src_info:
                # Fallback to config coordinates
                cell_cfg = self.config.get("cells", {}).get(source_id, {})
                gnb_pos = tuple(cell_cfg.get("position", [0.0, 0.0]))
            else:
                gnb_pos = src_info["position"]

            # Filter and distribute to UEs
            for ue_id, ue_info in self._entities.items():
                if ue_info["type"] != "ue":
                    continue

                ue_pos = ue_info["position"]
                d2d_m = math.hypot(ue_pos[0] - gnb_pos[0], ue_pos[1] - gnb_pos[1])
                # Ensure minimum 10m distance for UMa valid domain
                d2d_m = max(d2d_m, 10.0)

                rsrp_dbm = compute_rsrp(
                    d2d_m=d2d_m,
                    p_tx_dbm=P_TX_DBM_DEFAULT,
                    n_re=N_RE_TOTAL_DEFAULT,
                    fc_ghz=self.fc_ghz,
                    h_bs=self.h_bs,
                    h_ut=self.h_ut,
                )

                # Physical sensitivity filtering (PLAN §1.3: strict threshold -140 dBm, no Q_rxlevmin)
                if is_signal_detectable(rsrp_dbm, self.sensitivity_threshold_rsrp):
                    deliver_msg = dict(msg)
                    deliver_msg["rsrp_dbm"] = round(rsrp_dbm, 2)
                    deliver_msg["d2d_m"] = round(d2d_m, 2)
                    deliver_msg["target_ue"] = ue_id
                    try:
                        send_framed_msg(ue_info["sock"], deliver_msg)
                    except (OSError, BrokenPipeError):
                        pass
                else:
                    logger.debug(
                        f"Broadcast dropped for {ue_id}: RSRP {rsrp_dbm:.2f} dBm < "
                        f"threshold {self.sensitivity_threshold_rsrp:.2f} dBm"
                    )

    def _handle_prach_msg1(self, msg: dict) -> None:
        """Handle Msg1 PRACH Preamble transmission and track contention."""
        ue_id = msg["ue_id"]
        pci = msg.get("pci", 1)
        preamble_idx = msg.get("preamble_index", 0)
        slot = msg.get("slot", 0)

        key = (pci, slot, preamble_idx)
        with self._lock:
            if key not in self._prach_records:
                self._prach_records[key] = []
            self._prach_records[key].append(ue_id)

            gnb_id = self._pci_to_gnb.get(pci)
            if gnb_id and gnb_id in self._entities:
                gnb_sock = self._entities[gnb_id]["sock"]
                try:
                    send_framed_msg(gnb_sock, msg)
                except (OSError, BrokenPipeError):
                    pass

    def _handle_rar_msg2(self, msg: dict) -> None:
        """Handle Msg2 RAR from gNB and deliver to all contending UEs."""
        pci = msg.get("pci", 1)
        slot = msg.get("slot", 0)
        rapid = msg.get("rapid", 0)

        key = (pci, slot, rapid)
        with self._lock:
            contending_ues = self._prach_records.get(key, [])
            for ue_id in contending_ues:
                if ue_id in self._entities:
                    ue_sock = self._entities[ue_id]["sock"]
                    try:
                        send_framed_msg(ue_sock, msg)
                    except (OSError, BrokenPipeError):
                        pass

    def _handle_msg3(self, msg: dict) -> None:
        """Handle Msg3 RRCSetupRequest and forward to gNB."""
        pci = msg.get("pci", 1)
        with self._lock:
            gnb_id = self._pci_to_gnb.get(pci)
            if gnb_id and gnb_id in self._entities:
                gnb_sock = self._entities[gnb_id]["sock"]
                try:
                    send_framed_msg(gnb_sock, msg)
                except (OSError, BrokenPipeError):
                    pass

    def _handle_msg4(self, msg: dict) -> None:
        """Handle Msg4 RRCSetup with Contention Resolution Identity and broadcast to cell."""
        pci = msg.get("pci", 1)
        with self._lock:
            # Deliver to all UEs connected to this cell / PCI
            for ue_id, ue_info in self._entities.items():
                if ue_info["type"] == "ue" and ue_info["pci"] == pci:
                    try:
                        send_framed_msg(ue_info["sock"], msg)
                    except (OSError, BrokenPipeError):
                        pass

    def _handle_unicast(self, msg: dict) -> None:
        """Route direct unicast message to target entity."""
        target_id = msg.get("target_id")
        with self._lock:
            target_info = self._entities.get(target_id)
            if target_info:
                try:
                    send_framed_msg(target_info["sock"], msg)
                except (OSError, BrokenPipeError):
                    pass


class AirClient:
    """Helper client for connecting an NF or UE to the Air process."""

    def __init__(
        self,
        entity_id: str,
        entity_type: str = "ue",
        air_host: str = "127.0.0.1",
        air_port: int = 38400,
        pci: int = 1,
        position: Tuple[float, float] = (0.0, 0.0),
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

    def connect(self) -> None:
        """Connect to Air process and register."""
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.connect((self.air_host, self.air_port))
        self._running = True

        # Send registration
        reg_msg = {
            "msg_type": "REGISTER",
            "entity_id": self.entity_id,
            "entity_type": self.entity_type,
            "pci": self.pci,
            "position": [self.position[0], self.position[1]],
        }
        send_framed_msg(self.sock, reg_msg)

        self._recv_thread = threading.Thread(
            target=self._recv_loop, name=f"AirClient-{self.entity_id}", daemon=True
        )
        self._recv_thread.start()

    def send(self, msg: dict) -> None:
        """Send framed message to Air."""
        if self.sock:
            send_framed_msg(self.sock, msg)

    def update_position(self, x: float, y: float) -> None:
        """Update UE position in Air medium."""
        self.position = (x, y)
        self.send({
            "msg_type": "UPDATE_POSITION",
            "entity_id": self.entity_id,
            "position": [x, y],
        })

    def _recv_loop(self) -> None:
        while self._running and self.sock:
            msg = recv_framed_msg(self.sock)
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
        if self.sock:
            try:
                self.sock.close()
            except OSError:
                pass
            self.sock = None
        if self._recv_thread and self._recv_thread.is_alive():
            self._recv_thread.join(timeout=0.5)


class UeRachController:
    """UE RACH Controller implementing 4-step RACH, contention detection, and virtual clock backoff."""

    def __init__(
        self,
        ue_id: str,
        air_client: AirClient,
        local_clock: LocalClock,
        pci: int = 1,
    ) -> None:
        self.ue_id = ue_id
        self.air_client = air_client
        self.local_clock = local_clock
        self.pci = pci

        self.ue_identity: Optional[str] = None
        self.tc_rnti: Optional[int] = None
        self.c_rnti: Optional[int] = None
        self.state: str = "IDLE"  # IDLE, WAIT_RAR, WAIT_MSG4, CONNECTED, BACKOFF
        self.contention_failed: bool = False
        self.had_contention_failure: bool = False
        self.rach_success: bool = False
        self.retransmissions: int = 0

        self.air_client.on_message_callback = self._handle_incoming_message

    def start_rach(
        self,
        preamble_index: int = 23,
        slot: int = 0,
        ue_identity: Optional[str] = None,
    ) -> None:
        """Initiate PRACH Msg1."""
        self.ue_identity = ue_identity or f"ue_rand_{self.ue_id}"
        self.state = "WAIT_RAR"
        self.contention_failed = False
        self.rach_success = False

        msg1 = {
            "msg_type": "PRACH_MSG1",
            "ue_id": self.ue_id,
            "pci": self.pci,
            "preamble_index": preamble_index,
            "slot": slot,
        }
        self.air_client.send(msg1)

    def _handle_incoming_message(self, msg: dict) -> None:
        msg_type = msg.get("msg_type")

        if msg_type == "RAR_MSG2" and self.state == "WAIT_RAR":
            # Received Msg2 RAR
            self.tc_rnti = msg.get("tc_rnti")
            self.state = "WAIT_MSG4"

            # Transmit Msg3 RRCSetupRequest with UE identity
            msg3 = {
                "msg_type": "MSG3_RRC_SETUP_REQ",
                "ue_id": self.ue_id,
                "pci": self.pci,
                "tc_rnti": self.tc_rnti,
                "ue_identity": self.ue_identity,
                "establishment_cause": "mo-Signalling",
            }
            self.air_client.send(msg3)

        elif msg_type == "MSG4_RRC_SETUP" and self.state == "WAIT_MSG4":
            rx_contention_id = msg.get("contention_resolution_id")
            if rx_contention_id == self.ue_identity:
                # Contention Resolution Success
                self.rach_success = True
                self.c_rnti = self.tc_rnti
                self.state = "CONNECTED"
            else:
                # Contention Resolution Failed -> initiate Backoff via LocalClock
                self.contention_failed = True
                self.had_contention_failure = True
                self.state = "BACKOFF"
                self.retransmissions += 1

                # Schedule Backoff using virtual LocalClock (PLAN §8.4: strictly no time.sleep)
                backoff_ms = msg.get("backoff_ms", 20)
                self.local_clock.call_later(
                    backoff_ms,
                    self._on_backoff_expired,
                )

    def _on_backoff_expired(self) -> None:
        """Callback triggered when virtual backoff timer expires."""
        if self.state == "BACKOFF":
            logger.info(f"{self.ue_id}: Backoff timer expired, retransmitting PRACH Msg1")
            self.start_rach(preamble_index=23, slot=1, ue_identity=self.ue_identity)
