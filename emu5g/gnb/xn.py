"""gNB Xn Interface Server and Client (TS 38.423).

Enables direct peer-to-peer XnAP communication between gNodeBs over TCP sockets:
- HandoverRequest
- HandoverRequestAcknowledge
- SNStatusTransfer
- UEContextRelease
Frames messages with 4-byte big-endian length prefix.
Emits trace events on Xn interface.
"""

import asyncio
import logging
import struct
from typing import Any, Callable, Dict, Optional, Tuple

from emu5g.common.trace import format_node_name, make_trace_event
from emu5g.xnap.codec import (
    decode_handover_request,
    decode_handover_request_ack,
    decode_sn_status_transfer,
    decode_ue_context_release,
    decode_xnap_pdu,
)

logger = logging.getLogger(__name__)


class GnbXnServer:
    """Xn interface TCP server and peer client for a gNodeB."""

    def __init__(
        self,
        gnb_pci: int,
        host: str = "127.0.0.2",
        port: int = 38422,
        rrc_conn: Optional[Any] = None,
        clock: Optional[Any] = None,
        trace_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
        run_id: str = "xn-run",
    ):
        self.gnb_pci = gnb_pci
        self.host = host
        self.port = port
        self.rrc_conn = rrc_conn
        self.clock = clock
        self.trace_callback = trace_callback
        self.run_id = run_id
        self.server: Optional[asyncio.Server] = None
        self.peers: Dict[int, Dict[str, Any]] = {}
        self._peer_connections: Dict[int, Tuple[asyncio.StreamReader, asyncio.StreamWriter]] = {}
        self._client_tasks: set[asyncio.Task] = set()
        self._incoming_writers: set[asyncio.StreamWriter] = set()

    def register_peer(self, peer_pci: int, host: str, port: int) -> None:
        """Register a peer gNB for Xn communication."""
        self.peers[peer_pci] = {"host": host, "port": port}

    def has_peer(self, peer_pci: int) -> bool:
        return peer_pci in self.peers

    async def start(self) -> None:
        """Start listening for incoming Xn connections."""
        self._loop = asyncio.get_running_loop()
        self.server = await asyncio.start_server(self._handle_client, self.host, self.port)
        logger.info(f"gNB {self.gnb_pci}: Xn server listening on {self.host}:{self.port}")

    async def stop(self) -> None:
        """Stop Xn server and close connections."""
        for t in list(self._client_tasks):
            if not t.done():
                t.cancel()
        if self._client_tasks:
            await asyncio.gather(*self._client_tasks, return_exceptions=True)
            self._client_tasks.clear()
        for w in list(self._incoming_writers):
            try:
                w.close()
                await asyncio.wait_for(w.wait_closed(), timeout=0.5)
            except Exception:
                pass
        self._incoming_writers.clear()
        for pci, (reader, writer) in list(self._peer_connections.items()):
            try:
                writer.close()
                await asyncio.wait_for(writer.wait_closed(), timeout=0.5)
            except Exception:
                pass
        self._peer_connections.clear()
        if self.server:
            self.server.close()
            try:
                await asyncio.wait_for(self.server.wait_closed(), timeout=0.5)
            except Exception:
                pass
            self.server = None
        await asyncio.sleep(0.05)

    async def _handle_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        """Handle incoming Xn connections from peer gNBs."""
        cur_task = asyncio.current_task()
        if cur_task:
            self._client_tasks.add(cur_task)
        self._incoming_writers.add(writer)
        peer_addr = writer.get_extra_info("peername")
        logger.info(f"gNB {self.gnb_pci}: Accepted Xn connection from {peer_addr}")
        try:
            while True:
                len_bytes = await reader.readexactly(4)
                msg_len = struct.unpack("!I", len_bytes)[0]
                msg_bytes = await reader.readexactly(msg_len)

                dec = decode_xnap_pdu(msg_bytes)
                msg_name = dec.get("msg_name")
                now_ms = self.clock.now_ms() if self.clock else 0
                source_pci = dec.get("source_pci") or (1 if self.gnb_pci == 2 else 2)

                if self.trace_callback:
                    self.trace_callback(make_trace_event(
                        run_id=self.run_id,
                        ts_sim_ms=now_ms,
                        src=f"gNB#{source_pci}",
                        dst=f"gNB#{self.gnb_pci}",
                        kind="msg",
                        name=msg_name,
                        proto="xnap",
                        iface="Xn",
                        raw_hex=msg_bytes.hex(),
                        plain_hex=msg_bytes.hex(),
                        l4={"src": f"{peer_addr[0]}:{peer_addr[1]}", "dst": f"{self.host}:{self.port}", "ppid": 61},
                    ))

                if msg_name == "HandoverRequest":
                    if self.rrc_conn:
                        ack_bytes = self.rrc_conn.handle_xn_handover_request(msg_bytes)
                        if ack_bytes:
                            if self.trace_callback:
                                self.trace_callback(make_trace_event(
                                    run_id=self.run_id,
                                    ts_sim_ms=self.clock.now_ms() if self.clock else 0,
                                    src=f"gNB#{self.gnb_pci}",
                                    dst=f"gNB#{source_pci}",
                                    kind="msg",
                                    name="HandoverRequestAcknowledge",
                                    proto="xnap",
                                    iface="Xn",
                                    raw_hex=ack_bytes.hex(),
                                    plain_hex=ack_bytes.hex(),
                                    l4={"src": f"{self.host}:{self.port}", "dst": f"{peer_addr[0]}:{peer_addr[1]}", "ppid": 61},
                                ))
                            writer.write(struct.pack("!I", len(ack_bytes)) + ack_bytes)
                            await writer.drain()

                elif msg_name == "SNStatusTransfer":
                    if self.rrc_conn:
                        self.rrc_conn.handle_xn_sn_status_transfer(msg_bytes)

                elif msg_name == "UEContextRelease":
                    if self.rrc_conn:
                        source_ue_id = dec.get("source_ue_id")
                        if source_ue_id and source_ue_id in self.rrc_conn.ue_contexts:
                            del self.rrc_conn.ue_contexts[source_ue_id]
                            logger.info(f"gNB {self.gnb_pci}: Released UE context for C-RNTI 0x{source_ue_id:04x} via Xn")

        except (asyncio.IncompleteReadError, ConnectionResetError):
            pass
        except Exception as e:
            logger.warning(f"gNB {self.gnb_pci}: Error handling Xn connection from {peer_addr}: {e}")
        finally:
            if cur_task:
                self._client_tasks.discard(cur_task)
            self._incoming_writers.discard(writer)
            writer.close()
            try:
                await asyncio.wait_for(writer.wait_closed(), timeout=0.5)
            except Exception:
                pass

    async def _get_peer_connection(self, peer_pci: int) -> Tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        """Get or establish TCP connection to peer gNB."""
        if peer_pci in self._peer_connections:
            r, w = self._peer_connections[peer_pci]
            if not w.is_closing():
                return r, w

        peer = self.peers.get(peer_pci)
        if not peer:
            raise ValueError(f"Unknown peer PCI {peer_pci}")

        reader, writer = await asyncio.open_connection(peer["host"], peer["port"])
        self._peer_connections[peer_pci] = (reader, writer)
        return reader, writer

    async def send_handover_request(self, peer_pci: int, req_bytes: bytes) -> bytes:
        """Send HandoverRequest to peer gNB over Xn TCP socket and receive HandoverRequestAcknowledge."""
        reader, writer = await self._get_peer_connection(peer_pci)
        peer = self.peers[peer_pci]
        now_ms = self.clock.now_ms() if self.clock else 0

        if self.trace_callback:
            self.trace_callback(make_trace_event(
                run_id=self.run_id,
                ts_sim_ms=now_ms,
                src=f"gNB#{self.gnb_pci}",
                dst=f"gNB#{peer_pci}",
                kind="msg",
                name="HandoverRequest",
                proto="xnap",
                iface="Xn",
                raw_hex=req_bytes.hex(),
                plain_hex=req_bytes.hex(),
                l4={"src": f"{self.host}:{self.port}", "dst": f"{peer['host']}:{peer['port']}", "ppid": 61},
            ))

        writer.write(struct.pack("!I", len(req_bytes)) + req_bytes)
        await writer.drain()

        len_bytes = await reader.readexactly(4)
        ack_len = struct.unpack("!I", len_bytes)[0]
        ack_bytes = await reader.readexactly(ack_len)

        if self.trace_callback:
            self.trace_callback(make_trace_event(
                run_id=self.run_id,
                ts_sim_ms=self.clock.now_ms() if self.clock else 0,
                src=f"gNB#{peer_pci}",
                dst=f"gNB#{self.gnb_pci}",
                kind="msg",
                name="HandoverRequestAcknowledge",
                proto="xnap",
                iface="Xn",
                raw_hex=ack_bytes.hex(),
                plain_hex=ack_bytes.hex(),
                l4={"src": f"{peer['host']}:{peer['port']}", "dst": f"{self.host}:{self.port}", "ppid": 61},
            ))

        return ack_bytes

    async def send_sn_status_transfer(self, peer_pci: int, sn_bytes: bytes) -> None:
        """Send SNStatusTransfer to peer gNB over Xn TCP socket."""
        reader, writer = await self._get_peer_connection(peer_pci)
        peer = self.peers[peer_pci]
        now_ms = self.clock.now_ms() if self.clock else 0

        if self.trace_callback:
            self.trace_callback(make_trace_event(
                run_id=self.run_id,
                ts_sim_ms=now_ms,
                src=f"gNB#{self.gnb_pci}",
                dst=f"gNB#{peer_pci}",
                kind="msg",
                name="SNStatusTransfer",
                proto="xnap",
                iface="Xn",
                raw_hex=sn_bytes.hex(),
                plain_hex=sn_bytes.hex(),
                l4={"src": f"{self.host}:{self.port}", "dst": f"{peer['host']}:{peer['port']}", "ppid": 61},
            ))

        writer.write(struct.pack("!I", len(sn_bytes)) + sn_bytes)
        await writer.drain()

    async def send_ue_context_release(self, peer_pci: int, rel_bytes: bytes) -> None:
        """Send UEContextRelease to peer gNB over Xn TCP socket."""
        reader, writer = await self._get_peer_connection(peer_pci)
        peer = self.peers[peer_pci]
        now_ms = self.clock.now_ms() if self.clock else 0

        if self.trace_callback:
            self.trace_callback(make_trace_event(
                run_id=self.run_id,
                ts_sim_ms=now_ms,
                src=f"gNB#{self.gnb_pci}",
                dst=f"gNB#{peer_pci}",
                kind="msg",
                name="UEContextRelease",
                proto="xnap",
                iface="Xn",
                raw_hex=rel_bytes.hex(),
                plain_hex=rel_bytes.hex(),
                l4={"src": f"{self.host}:{self.port}", "dst": f"{peer['host']}:{peer['port']}", "ppid": 61},
            ))

        writer.write(struct.pack("!I", len(rel_bytes)) + rel_bytes)
        await writer.drain()
