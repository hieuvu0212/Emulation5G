"""AMF N2 (NGAP) server implementation (Task T2.1 per TS 38.413).

Binds TCP on 127.0.0.5:38412 with 4-byte length prefix framing.
Encapsulates NGAP APER PDUs, handles:
- NGSetupRequest -> NGSetupResponse / NGSetupFailure
- InitialUEMessage -> registers UE context, allocates AMF-UE-NGAP-ID
- UplinkNASTransport -> verifies context, delivers NAS
- DownlinkNASTransport -> transmits DL NAS to gNB
- ErrorIndication -> defensive protocol error handling
"""

import asyncio
import logging
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from emu5g.amf.ue_ctx import AmfUeContext
from emu5g.common.framing import async_read_frame, send_frame
from emu5g.common.ids import IdAllocator
from emu5g.common.trace import make_trace_event
from emu5g.nas.fgmm import decode_registration_request
from emu5g.ngap.codec import (
    decode_ngap_pdu,
    encode_downlink_nas_transport,
    encode_error_indication,
    encode_ng_setup_failure,
    encode_ng_setup_response,
)

logger = logging.getLogger(__name__)

AMF_DEFAULT_IP = "127.0.0.5"
AMF_DEFAULT_PORT = 38412
MAX_FRAME_SIZE = 1024 * 1024  # 1 MiB defensive limit per PLAN §1.5


class AmfN2Server:
    """AMF N2 interface TCP server."""

    def __init__(
        self,
        ip: str = AMF_DEFAULT_IP,
        port: int = AMF_DEFAULT_PORT,
        allowed_gnb_ips: Optional[Set[str]] = None,
        supported_mcc: str = "001",
        supported_mnc: str = "01",
        supported_tac: bytes = b"\x00\x00\x01",
        amf_name: str = "amf1",
        trace_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
    ):
        self.ip = ip
        self.port = port
        self.allowed_gnb_ips = allowed_gnb_ips or {"127.0.0.2", "127.0.0.3"}
        self.supported_mcc = supported_mcc
        self.supported_mnc = supported_mnc
        self.supported_tac = supported_tac
        self.amf_name = amf_name
        self.trace_callback = trace_callback

        self.server: Optional[asyncio.Server] = None
        self.id_allocator = IdAllocator("amf_ue_ngap_id", start=1, max_val=(1 << 40) - 1)
        self.ue_contexts: Dict[int, AmfUeContext] = {}  # amf_ue_ngap_id -> context
        self.ran_to_amf_map: Dict[Tuple[int, int], int] = {}  # (gnb_id, ran_ue_id) -> amf_ue_id

        # Connected gNodeB sessions: gnb_id -> writer
        self.gnb_sessions: Dict[int, asyncio.StreamWriter] = {}
        self.active_connections: List[asyncio.StreamWriter] = []
        self._running = False

    async def start(self) -> None:
        """Start listening on N2 TCP socket."""
        self._running = True
        self.server = await asyncio.start_server(self._handle_client, self.ip, self.port)
        logger.info(f"AMF N2 server listening on {self.ip}:{self.port}")

    async def stop(self) -> None:
        """Stop N2 server and close active connections."""
        self._running = False
        if self.server:
            self.server.close()
            await self.server.wait_closed()
        for w in list(self.active_connections):
            try:
                w.close()
                await w.wait_closed()
            except Exception:
                pass
        self.active_connections.clear()
        self.gnb_sessions.clear()
        logger.info("AMF N2 server stopped")

    async def _handle_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        """Handle incoming N2 connection from gNB."""
        peername = writer.get_extra_info("peername")
        client_ip = peername[0] if peername else "unknown"

        # Security check: only allowed gNB IPs
        if client_ip not in self.allowed_gnb_ips:
            logger.warning(f"AMF: Rejected unauthorized connection attempt from {client_ip}")
            writer.close()
            await writer.wait_closed()
            return

        self.active_connections.append(writer)
        gnb_id: Optional[int] = None

        try:
            while self._running:
                try:
                    pdu_bytes = await async_read_frame(reader, max_len=MAX_FRAME_SIZE)
                    if pdu_bytes is None:
                        break
                except asyncio.IncompleteReadError:
                    break
                except ValueError as ve:
                    logger.warning(f"AMF: Frame exceeds max limit or corrupted from {client_ip}: {ve}")
                    break

                try:
                    ngap_msg = decode_ngap_pdu(pdu_bytes)
                except Exception as e:
                    logger.warning(f"AMF: Malformed NGAP PDU from {client_ip}: {e}; sending ErrorIndication")
                    err_bytes = encode_error_indication(
                        cause=("protocol", "abstract-syntax-error-falsely-constructed-message")
                    )
                    await self._send_pdu(writer, err_bytes, client_ip, "ErrorIndication")
                    continue

                resp_bytes, gnb_identified = await self._process_message(ngap_msg, pdu_bytes, client_ip, writer)
                if gnb_identified is not None:
                    gnb_id = gnb_identified
                    self.gnb_sessions[gnb_id] = writer

                if resp_bytes:
                    await self._send_pdu(writer, resp_bytes, client_ip, "Response")
        except Exception as exc:
            logger.warning(f"AMF: Client handler exception for {client_ip}: {exc}")
        finally:
            if writer in self.active_connections:
                self.active_connections.remove(writer)
            if gnb_id and gnb_id in self.gnb_sessions:
                del self.gnb_sessions[gnb_id]
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass

    async def _process_message(
        self,
        msg: Dict[str, Any],
        raw_bytes: bytes,
        peer_ip: str,
        writer: asyncio.StreamWriter,
    ) -> Tuple[Optional[bytes], Optional[int]]:
        """Process decoded NGAP message and return (response_bytes, gnb_id)."""
        msg_name = msg.get("msg_name")
        named_ies = msg.get("named_ies", {})
        gnb_id_detected = None

        if msg_name == "NGSetupRequest":
            # 1. Validate PLMN / TAC
            supported_ta_list = named_ies.get("supported_ta_list", [])
            valid_config = False
            for ta_item in supported_ta_list:
                tac = ta_item.get("tAC", b"")
                if tac == self.supported_tac:
                    valid_config = True
                    break

            # GlobalRANNodeID
            ran_node_id = named_ies.get("global_ran_node_id")
            gnb_num = 1
            if ran_node_id and isinstance(ran_node_id, tuple) and len(ran_node_id) == 2:
                g_dict = ran_node_id[1]
                gnb_id_choice = g_dict.get("gNB-ID")
                if gnb_id_choice and isinstance(gnb_id_choice, tuple) and len(gnb_id_choice) == 2:
                    gnb_num = gnb_id_choice[1][0] if isinstance(gnb_id_choice[1], tuple) else gnb_id_choice[1]
            gnb_id_detected = gnb_num

            if not valid_config:
                logger.warning(f"AMF: NGSetup rejected: mismatched TAC or PLMN from {peer_ip}")
                fail_pdu = encode_ng_setup_failure(
                    cause=("misc", "unknown-PLMN-or-SNPN"),
                    time_to_wait="v1s",
                )
                return fail_pdu, None

            resp_pdu = encode_ng_setup_response(
                amf_name=self.amf_name,
                mcc=self.supported_mcc,
                mnc=self.supported_mnc,
            )
            return resp_pdu, gnb_id_detected

        elif msg_name == "InitialUEMessage":
            ran_ue_id = named_ies.get("ran_ue_ngap_id")
            nas_pdu = named_ies.get("nas_pdu", b"")
            user_loc = named_ies.get("user_location_information", {})
            cause = named_ies.get("rrc_establishment_cause", "mo-Signalling")
            s_tmsi = named_ies.get("fiveg_s_tmsi")

            # Allocate AMF-UE-NGAP-ID
            amf_ue_id = self.id_allocator.allocate()

            # Create context
            ctx = AmfUeContext(
                amf_ue_ngap_id=amf_ue_id,
                ran_ue_ngap_id=ran_ue_id,
                establishment_cause=cause,
                user_location=user_loc,
            )

            # Decode NAS
            if nas_pdu:
                try:
                    nas_dec = decode_registration_request(nas_pdu)
                    ctx.suci = nas_dec.get("suci")
                    ctx.supi = nas_dec.get("suci", {}).get("supi")
                    ctx.ngksi = nas_dec.get("ngksi", 7)
                    ctx.security_capabilities = nas_dec.get("sec_cap", {})
                    ctx.state = "5GMM-COMMON-PROCEDURE-INITIATED"
                    ctx.nas_messages_received.append(nas_pdu)
                except Exception as e:
                    logger.warning(f"AMF: Failed to decode NAS Registration Request: {e}")

            self.ue_contexts[amf_ue_id] = ctx
            self.ran_to_amf_map[(1, ran_ue_id)] = amf_ue_id
            logger.info(
                f"AMF: InitialUEMessage processed: RAN-UE-NGAP-ID={ran_ue_id} -> "
                f"allocated AMF-UE-NGAP-ID={amf_ue_id}, SUPI={ctx.supi}"
            )
            return None, None

        elif msg_name == "UplinkNASTransport":
            amf_ue_id = named_ies.get("amf_ue_ngap_id")
            ran_ue_id = named_ies.get("ran_ue_ngap_id")
            nas_pdu = named_ies.get("nas_pdu", b"")

            if amf_ue_id not in self.ue_contexts:
                logger.warning(f"AMF: Unknown local AMF-UE-NGAP-ID {amf_ue_id}; sending ErrorIndication")
                err_pdu = encode_error_indication(
                    cause=("radioNetwork", "unknown-local-UE-NGAP-ID"),
                    amf_ue_ngap_id=amf_ue_id,
                    ran_ue_ngap_id=ran_ue_id,
                )
                return err_pdu, None

            ctx = self.ue_contexts[amf_ue_id]
            ctx.nas_ul_count += 1
            ctx.nas_messages_received.append(nas_pdu)
            logger.info(f"AMF: Received UplinkNASTransport for AMF-UE-NGAP-ID={amf_ue_id} ({len(nas_pdu)} bytes)")
            return None, None

        return None, None

    async def send_downlink_nas_transport(
        self,
        amf_ue_ngap_id: int,
        nas_pdu: bytes,
        gnb_id: int = 1,
    ) -> None:
        """Transmit DownlinkNASTransport message to gNB for the given UE."""
        ctx = self.ue_contexts.get(amf_ue_ngap_id)
        if not ctx:
            raise KeyError(f"No AMF UE context for AMF-UE-NGAP-ID {amf_ue_ngap_id}")

        writer = self.gnb_sessions.get(gnb_id)
        if not writer:
            # Fallback to any active connection
            if not self.active_connections:
                raise ConnectionError("No active gNodeB connection to transmit DownlinkNASTransport")
            writer = self.active_connections[0]

        dl_pdu = encode_downlink_nas_transport(
            amf_ue_ngap_id=amf_ue_ngap_id,
            ran_ue_ngap_id=ctx.ran_ue_ngap_id,
            nas_pdu=nas_pdu,
        )
        ctx.nas_dl_count += 1
        peername = writer.get_extra_info("peername")
        dst_ip = peername[0] if peername else "127.0.0.2"
        await self._send_pdu(writer, dl_pdu, dst_ip, "DownlinkNASTransport")

    async def _send_pdu(
        self,
        writer: asyncio.StreamWriter,
        pdu_bytes: bytes,
        dst_ip: str,
        name: str,
    ) -> None:
        """Send framed PDU over TCP and emit trace event with SCTP PPID 60."""
        send_frame(writer, pdu_bytes)
        await writer.drain()

        if self.trace_callback:
            ev = make_trace_event(
                run_id="amf_session",
                ts_sim_ms=0,
                src="AMF",
                dst="gNB",
                iface="N2",
                proto="ngap",
                name=name,
                kind="msg",
                raw_hex=pdu_bytes.hex(),
                plain_hex=pdu_bytes.hex(),
                l4={
                    "proto": "sctp",
                    "src": f"{self.ip}:{self.port}",
                    "dst": f"{dst_ip}:38412",
                    "ppid": 60,
                },
            )
            self.trace_callback(ev)
