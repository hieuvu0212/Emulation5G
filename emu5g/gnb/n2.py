"""gNodeB N2 (NGAP) client implementation (Task T2.1 per TS 38.413).

Manages N2 connection to AMF (127.0.0.5:38412):
- Binds source IP 127.0.0.2 with 4-byte framing.
- Performs NGSetup procedure (NGSetupRequest -> NGSetupResponse).
- Queues NAS until NGSetup completes.
- Dispatches InitialUEMessage for newly connected UEs.
- Routes DownlinkNASTransport to UE and UplinkNASTransport to AMF.
- Maintains mapping between C-RNTI, RAN-UE-NGAP-ID, and AMF-UE-NGAP-ID.
"""

import asyncio
import logging
from typing import Any, Callable, Dict, List, Optional, Tuple
import uuid

from emu5g.common.framing import async_read_frame, send_frame
from emu5g.common.ids import IdAllocator
from emu5g.common.trace import make_trace_event
from emu5g.ngap.codec import (
    decode_ngap_pdu,
    encode_initial_ue_message,
    encode_ng_setup_request,
    encode_uplink_nas_transport,
    encode_ue_radio_capability_info_indication,
    encode_initial_context_setup_response,
    encode_ue_context_release_request,
    encode_ue_context_release_complete,
    encode_handover_required,
    encode_handover_notify,
    encode_path_switch_request,
)

logger = logging.getLogger(__name__)

GNB_DEFAULT_IP = "127.0.0.2"
AMF_DEFAULT_IP = "127.0.0.5"
AMF_DEFAULT_PORT = 38412
MAX_FRAME_SIZE = 1024 * 1024

TIME_TO_WAIT_MS = {
    "v1s": 1000,
    "v2s": 2000,
    "v5s": 5000,
    "v10s": 10000,
    "v20s": 20000,
    "v60s": 60000,
}


class GnbN2Client:
    """gNodeB N2 interface client connected to AMF."""

    def __init__(
        self,
        gnb_id: int = 1,
        local_ip: str = GNB_DEFAULT_IP,
        amf_ip: str = AMF_DEFAULT_IP,
        amf_port: int = AMF_DEFAULT_PORT,
        cell_identity: int = 1,
        tac: bytes = b"\x00\x00\x01",
        mcc: str = "001",
        mnc: str = "01",
        clock: Optional[Any] = None,
        run_id: Optional[str] = None,
        trace_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
        dl_nas_callback: Optional[Callable[[int, bytes], None]] = None,
    ):
        self.gnb_id = gnb_id
        self.local_ip = local_ip
        self.amf_ip = amf_ip
        self.amf_port = amf_port
        self.cell_identity = cell_identity
        self.tac = tac
        self.mcc = mcc
        self.mnc = mnc
        self.clock = clock
        self.run_id = run_id or str(uuid.uuid4())
        self.trace_callback = trace_callback
        self.dl_nas_callback = dl_nas_callback
        self.initial_context_setup_callback: Optional[Callable[[int, Dict[str, Any]], None]] = None
        self.pdu_session_resource_setup_callback: Optional[Callable[[int, Dict[str, Any]], None]] = None
        self.pdu_session_resource_modify_callback: Optional[Callable[[int, Dict[str, Any]], None]] = None
        self.pdu_session_resource_release_callback: Optional[Callable[[int, Dict[str, Any]], None]] = None
        self.ue_context_release_command_callback: Optional[Callable[[int, Dict[str, Any]], None]] = None
        self.paging_callback: Optional[Callable[[int, Dict[str, Any]], None]] = None
        self.path_switch_ack_callback: Optional[Callable[[int, bytes], None]] = None
        self.handover_command_callback: Optional[Callable[[int, bytes], None]] = None

        self.reader: Optional[asyncio.StreamReader] = None
        self.writer: Optional[asyncio.StreamWriter] = None
        self.is_connected = False
        self.is_ng_setup_complete = False

        self.id_allocator = IdAllocator("ran_ue_ngap_id", start=1, max_val=(1 << 32) - 1)
        self.c_rnti_to_ran_id: Dict[int, int] = {}
        self.ran_id_to_c_rnti: Dict[int, int] = {}
        self.ran_id_to_amf_id: Dict[int, int] = {}
        self.amf_id_to_ran_id: Dict[int, int] = {}

        # Outbox queue for InitialUEMessages while NGSetup is pending
        self.pending_initial_ue_queue: List[Dict[str, Any]] = []
        self._read_task: Optional[asyncio.Task] = None
        self.last_ng_setup_response: Optional[Dict[str, Any]] = None
        self._setup_event: Optional[asyncio.Event] = None
        self._retry_task: Optional[asyncio.Task] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None

    async def connect(self) -> None:
        """Establish TCP connection to AMF from local_ip."""
        self._loop = asyncio.get_running_loop()
        self.reader, self.writer = await asyncio.open_connection(
            self.amf_ip,
            self.amf_port,
            local_addr=(self.local_ip, 0),
        )
        self.is_connected = True
        self._read_task = asyncio.create_task(self._reader_loop())
        logger.info(f"gNB {self.gnb_id} connected to AMF at {self.amf_ip}:{self.amf_port}")

    async def disconnect(self) -> None:
        """Disconnect from AMF."""
        self.is_connected = False
        self.is_ng_setup_complete = False
        if self._retry_task and not self._retry_task.done():
            self._retry_task.cancel()
            self._retry_task = None
        if self._read_task:
            self._read_task.cancel()
            try:
                await self._read_task
            except (asyncio.CancelledError, Exception):
                pass
            self._read_task = None
        if self.writer:
            try:
                self.writer.close()
                await asyncio.wait_for(self.writer.wait_closed(), timeout=0.5)
            except Exception:
                pass
            self.writer = None
            self.reader = None
        await asyncio.sleep(0.05)
        logger.info(f"gNB {self.gnb_id} disconnected from AMF")

    async def setup(self) -> bool:
        """Perform NGSetup handshake with AMF."""
        if not self.is_connected:
            await self.connect()

        self._setup_event = asyncio.Event()
        req_pdu = encode_ng_setup_request(
            gnb_id=self.gnb_id,
            mcc=self.mcc,
            mnc=self.mnc,
            tac=self.tac,
            default_paging_drx="v128",
        )
        await self._send_pdu(req_pdu, "NGSetupRequest")

        # Wait for setup response or failure with timeout
        try:
            await asyncio.wait_for(self._setup_event.wait(), timeout=2.0)
        except asyncio.TimeoutError:
            pass

        return self.is_ng_setup_complete

    def _on_retry_timer(self) -> None:
        if self._loop and self._loop.is_running():
            asyncio.run_coroutine_threadsafe(self._retry_setup(), self._loop)
        else:
            try:
                loop = asyncio.get_running_loop()
                loop.create_task(self._retry_setup())
            except RuntimeError:
                logger.error("gNB N2: no running event loop for _retry_setup")

    def _schedule_retry(self, delay_ms: int) -> None:
        if self.clock and hasattr(self.clock, "call_at"):
            self.clock.call_at(self.clock.now_ms() + delay_ms, self._on_retry_timer)
        else:
            if self._loop and self._loop.is_running():
                asyncio.run_coroutine_threadsafe(self._delayed_retry(delay_ms / 1000.0), self._loop)
            else:
                try:
                    self._retry_task = asyncio.create_task(self._delayed_retry(delay_ms / 1000.0))
                except RuntimeError:
                    logger.error("gNB N2: no running event loop for _delayed_retry")

    async def _delayed_retry(self, delay_sec: float) -> None:
        try:
            await asyncio.sleep(delay_sec)
            await self._retry_setup()
        except asyncio.CancelledError:
            pass

    async def _retry_setup(self) -> None:
        if self.is_connected and not self.is_ng_setup_complete:
            req_pdu = encode_ng_setup_request(
                gnb_id=self.gnb_id,
                mcc=self.mcc,
                mnc=self.mnc,
                tac=self.tac,
                default_paging_drx="v128",
            )
            await self._send_pdu(req_pdu, "NGSetupRequest")

    async def send_initial_ue_message(
        self,
        c_rnti: int,
        nas_pdu: bytes,
        establishment_cause: str = "mo-Signalling",
        fiveg_s_tmsi: Optional[Dict[str, Any]] = None,
    ) -> int:
        """Send InitialUEMessage to AMF carrying NAS Registration Request.
        
        If NGSetup is not yet complete, enqueues until setup finishes.
        Returns:
            ran_ue_ngap_id allocated for the UE.
        """
        ran_ue_id = self.c_rnti_to_ran_id.get(c_rnti)
        if ran_ue_id is None:
            ran_ue_id = self.id_allocator.allocate()
            self.c_rnti_to_ran_id[c_rnti] = ran_ue_id
            self.ran_id_to_c_rnti[ran_ue_id] = c_rnti

        entry = {
            "c_rnti": c_rnti,
            "ran_ue_id": ran_ue_id,
            "nas_pdu": nas_pdu,
            "establishment_cause": establishment_cause,
            "fiveg_s_tmsi": fiveg_s_tmsi,
        }

        if not self.is_ng_setup_complete:
            logger.info(f"gNB: NGSetup pending, queuing InitialUEMessage for C-RNTI=0x{c_rnti:04x}")
            self.pending_initial_ue_queue.append(entry)
            return ran_ue_id

        await self._dispatch_initial_ue(entry)
        return ran_ue_id

    async def _dispatch_initial_ue(self, entry: Dict[str, Any]) -> None:
        """Construct and transmit InitialUEMessage PDU."""
        pdu = encode_initial_ue_message(
            ran_ue_ngap_id=entry["ran_ue_id"],
            nas_pdu=entry["nas_pdu"],
            cell_identity=self.cell_identity,
            tac=self.tac,
            mcc=self.mcc,
            mnc=self.mnc,
            establishment_cause=entry.get("establishment_cause", "mo-Signalling"),
            fiveg_s_tmsi=entry.get("fiveg_s_tmsi"),
        )
        await self._send_pdu(pdu, "InitialUEMessage")

    async def send_uplink_nas_transport(
        self,
        c_rnti: int,
        nas_pdu: bytes,
    ) -> None:
        """Transmit UplinkNASTransport to AMF for existing UE context."""
        ran_ue_id = self.c_rnti_to_ran_id.get(c_rnti, c_rnti)
        amf_ue_id = self.ran_id_to_amf_id.get(ran_ue_id, 1)

        pdu = encode_uplink_nas_transport(
            amf_ue_ngap_id=amf_ue_id,
            ran_ue_ngap_id=ran_ue_id,
            nas_pdu=nas_pdu,
            cell_identity=self.cell_identity,
            tac=self.tac,
            mcc=self.mcc,
            mnc=self.mnc,
        )
        await self._send_pdu(pdu, "UplinkNASTransport")

    async def send_ue_radio_capability_info_indication(
        self,
        c_rnti: int,
        ue_radio_capability: bytes,
    ) -> None:
        """Transmit NGAP UERadioCapabilityInfoIndication to AMF."""
        ran_ue_id = self.c_rnti_to_ran_id.get(c_rnti)
        if ran_ue_id is None:
            raise KeyError(f"No RAN-UE-NGAP-ID for C-RNTI 0x{c_rnti:04x}")

        amf_ue_id = self.ran_id_to_amf_id.get(ran_ue_id)
        if amf_ue_id is None:
            raise ValueError(f"Cannot send UERadioCapabilityInfoIndication: no AMF-UE-NGAP-ID learned for RAN-UE-NGAP-ID {ran_ue_id}")

        pdu = encode_ue_radio_capability_info_indication(
            amf_ue_ngap_id=amf_ue_id,
            ran_ue_ngap_id=ran_ue_id,
            ue_radio_capability=ue_radio_capability,
        )
        await self._send_pdu(pdu, "UERadioCapabilityInfoIndication")

    async def _send_pdu(self, pdu_bytes: bytes, name: str) -> None:
        """Send framed PDU over TCP and emit trace event with SCTP PPID 60."""
        if not self.writer:
            raise ConnectionError("gNB N2 client not connected")

        send_frame(self.writer, pdu_bytes)
        await self.writer.drain()

        if self.trace_callback:
            peername = self.writer.get_extra_info("peername")
            dst_str = f"{peername[0]}:{peername[1]}" if peername else f"{self.amf_ip}:{self.amf_port}"
            sockname = self.writer.get_extra_info("sockname")
            src_str = f"{sockname[0]}:{sockname[1]}" if sockname else f"{self.local_ip}:38412"

            ts_sim = self.clock.now_ms() if self.clock else 0
            ev = make_trace_event(
                run_id=self.run_id,
                ts_sim_ms=ts_sim,
                src=f"gNB#{self.gnb_id}",
                dst="AMF",
                iface="N2",
                proto="ngap",
                name=name,
                kind="msg",
                raw_hex=pdu_bytes.hex(),
                plain_hex=pdu_bytes.hex(),
                l4={
                    "proto": "sctp",
                    "src": src_str,
                    "dst": dst_str,
                    "ppid": 60,
                },
            )
            self.trace_callback(ev)

    async def _reader_loop(self) -> None:
        """Receive and process incoming messages from AMF."""
        try:
            while self.is_connected and self.reader:
                try:
                    pdu_bytes = await async_read_frame(self.reader, max_len=MAX_FRAME_SIZE)
                    if pdu_bytes is None:
                        break
                except asyncio.IncompleteReadError:
                    break
                except ValueError as ve:
                    logger.warning(f"gNB N2 reader error: {ve}")
                    break

                try:
                    msg = decode_ngap_pdu(pdu_bytes)
                except Exception as e:
                    logger.warning(f"gNB: Failed to decode NGAP PDU from AMF: {e}")
                    continue

                msg_name = msg.get("msg_name")
                named_ies = msg.get("named_ies", {})

                if msg_name == "NGSetupResponse":
                    self.is_ng_setup_complete = True
                    self.last_ng_setup_response = msg
                    logger.info(f"gNB {self.gnb_id}: NGSetup successful with AMF '{named_ies.get('amf_name')}'")
                    if self._setup_event:
                        self._setup_event.set()

                    # Flush any queued InitialUEMessages
                    while self.pending_initial_ue_queue:
                        queued_entry = self.pending_initial_ue_queue.pop(0)
                        await self._dispatch_initial_ue(queued_entry)

                elif msg_name == "NGSetupFailure":
                    self.is_ng_setup_complete = False
                    cause = named_ies.get("cause")
                    time_to_wait = named_ies.get("time_to_wait")
                    logger.warning(f"gNB {self.gnb_id}: NGSetup rejected by AMF. Cause: {cause}, TimeToWait: {time_to_wait}")
                    if self._setup_event:
                        self._setup_event.set()
                    if time_to_wait in TIME_TO_WAIT_MS:
                        self._schedule_retry(TIME_TO_WAIT_MS[time_to_wait])

                elif msg_name == "DownlinkNASTransport":
                    amf_ue_id = named_ies.get("amf_ue_ngap_id")
                    ran_ue_id = named_ies.get("ran_ue_ngap_id")
                    nas_pdu = named_ies.get("nas_pdu", b"")

                    # Learn mapping
                    if ran_ue_id is not None and amf_ue_id is not None:
                        self.ran_id_to_amf_id[ran_ue_id] = amf_ue_id
                        self.amf_id_to_ran_id[amf_ue_id] = ran_ue_id

                    c_rnti = self.ran_id_to_c_rnti.get(ran_ue_id, ran_ue_id or 0)
                    logger.info(
                        f"gNB {self.gnb_id}: Received DownlinkNASTransport for "
                        f"RAN-UE-NGAP-ID={ran_ue_id} (C-RNTI=0x{c_rnti:04x}), AMF-UE-NGAP-ID={amf_ue_id}"
                    )
                    if self.dl_nas_callback and c_rnti:
                        self.dl_nas_callback(c_rnti, nas_pdu)

                elif msg_name == "InitialContextSetupRequest":
                    amf_ue_id = named_ies.get("amf_ue_ngap_id")
                    ran_ue_id = named_ies.get("ran_ue_ngap_id")
                    if ran_ue_id is not None and amf_ue_id is not None:
                        self.ran_id_to_amf_id[ran_ue_id] = amf_ue_id
                        self.amf_id_to_ran_id[amf_ue_id] = ran_ue_id

                    c_rnti = self.ran_id_to_c_rnti.get(ran_ue_id, 0)
                    logger.info(
                        f"gNB {self.gnb_id}: Received InitialContextSetupRequest for "
                        f"RAN-UE-NGAP-ID={ran_ue_id} (C-RNTI=0x{c_rnti:04x}), AMF-UE-NGAP-ID={amf_ue_id}"
                    )
                    if self.initial_context_setup_callback and c_rnti:
                        self.initial_context_setup_callback(c_rnti, msg)

                elif msg_name == "PDUSessionResourceSetupRequest":
                    amf_ue_id = named_ies.get("amf_ue_ngap_id")
                    ran_ue_id = named_ies.get("ran_ue_ngap_id")
                    if ran_ue_id is not None and amf_ue_id is not None:
                        self.ran_id_to_amf_id[ran_ue_id] = amf_ue_id
                        self.amf_id_to_ran_id[amf_ue_id] = ran_ue_id

                    c_rnti = self.ran_id_to_c_rnti.get(ran_ue_id, 0)
                    logger.info(
                        f"gNB {self.gnb_id}: Received PDUSessionResourceSetupRequest for "
                        f"RAN-UE-NGAP-ID={ran_ue_id} (C-RNTI=0x{c_rnti:04x}), AMF-UE-NGAP-ID={amf_ue_id}"
                    )
                    if self.pdu_session_resource_setup_callback and c_rnti:
                        self.pdu_session_resource_setup_callback(c_rnti, msg)

                elif msg_name == "PDUSessionResourceModifyRequest":
                    amf_ue_id = named_ies.get("amf_ue_ngap_id")
                    ran_ue_id = named_ies.get("ran_ue_ngap_id")
                    c_rnti = self.ran_id_to_c_rnti.get(ran_ue_id, 0)
                    logger.info(f"gNB {self.gnb_id}: Received PDUSessionResourceModifyRequest for RAN-UE-NGAP-ID={ran_ue_id} (C-RNTI=0x{c_rnti:04x})")
                    if self.pdu_session_resource_modify_callback and c_rnti:
                        self.pdu_session_resource_modify_callback(c_rnti, msg)

                elif msg_name == "PDUSessionResourceReleaseCommand":
                    amf_ue_id = named_ies.get("amf_ue_ngap_id")
                    ran_ue_id = named_ies.get("ran_ue_ngap_id")
                    c_rnti = self.ran_id_to_c_rnti.get(ran_ue_id, 0)
                    logger.info(
                        f"gNB {self.gnb_id}: Received PDUSessionResourceReleaseCommand for "
                        f"RAN-UE-NGAP-ID={ran_ue_id} (C-RNTI=0x{c_rnti:04x}), AMF-UE-NGAP-ID={amf_ue_id}"
                    )
                    if self.pdu_session_resource_release_callback and c_rnti:
                        self.pdu_session_resource_release_callback(c_rnti, msg)

                elif msg_name == "Paging":
                    s_tmsi = named_ies.get("fiveg_s_tmsi")
                    s_tmsi_hex = f"{s_tmsi:012x}" if s_tmsi else "0"
                    logger.info(f"gNB {self.gnb_id}: Received NGAP Paging for 5G-S-TMSI=0x{s_tmsi_hex}")
                    if getattr(self, "paging_callback", None):
                        self.paging_callback(s_tmsi, named_ies)

                elif msg_name == "HandoverRequest":
                    amf_ue_id = named_ies.get("amf_ue_ngap_id")
                    logger.info(f"gNB {self.gnb_id}: Received HandoverRequest from AMF for AMF-UE-NGAP-ID={amf_ue_id}")
                    if getattr(self, "handover_request_callback", None):
                        ack_bytes = self.handover_request_callback(msg, pdu_bytes)
                        if ack_bytes:
                            await self._send_pdu(ack_bytes, "HandoverRequestAcknowledge")

                elif msg_name == "UEContextReleaseCommand":
                    amf_ue_id = named_ies.get("amf_ue_ngap_id")
                    ran_ue_id = named_ies.get("ran_ue_ngap_id")
                    if ran_ue_id is not None and amf_ue_id is not None:
                        self.ran_id_to_amf_id[ran_ue_id] = amf_ue_id
                        self.amf_id_to_ran_id[amf_ue_id] = ran_ue_id

                    c_rnti = self.ran_id_to_c_rnti.get(ran_ue_id, 0)
                    logger.info(
                        f"gNB {self.gnb_id}: Received UEContextReleaseCommand for "
                        f"RAN-UE-NGAP-ID={ran_ue_id} (C-RNTI=0x{c_rnti:04x}), AMF-UE-NGAP-ID={amf_ue_id}"
                    )
                    if self.ue_context_release_command_callback and c_rnti:
                        self.ue_context_release_command_callback(c_rnti, msg)

                    await self.send_ue_context_release_complete(c_rnti, amf_ue_id=amf_ue_id, ran_ue_id=ran_ue_id)

                elif msg_name == "PathSwitchRequestAcknowledge":
                    ran_ue_id = named_ies.get("ran_ue_ngap_id")
                    c_rnti = self.ran_id_to_c_rnti.get(ran_ue_id, ran_ue_id or 0)
                    logger.info(f"gNB {self.gnb_id}: Received PathSwitchRequestAcknowledge for C-RNTI 0x{c_rnti:04x}")
                    if self.path_switch_ack_callback and c_rnti:
                        self.path_switch_ack_callback(c_rnti, pdu_bytes)

                elif msg_name == "HandoverCommand":
                    ran_ue_id = named_ies.get("ran_ue_ngap_id")
                    c_rnti = self.ran_id_to_c_rnti.get(ran_ue_id, ran_ue_id or 0)
                    logger.info(f"gNB {self.gnb_id}: Received HandoverCommand for C-RNTI 0x{c_rnti:04x}")
                    if self.handover_command_callback and c_rnti:
                        self.handover_command_callback(c_rnti, pdu_bytes)

        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.warning(f"gNB N2 reader loop terminated with exception: {e}")
        finally:
            self.is_connected = False

    async def send_initial_context_setup_response(
        self,
        c_rnti: int,
    ) -> None:
        """Transmit NGAP InitialContextSetupResponse to AMF (TS 38.413 §8.3.1)."""
        ran_ue_id = self.c_rnti_to_ran_id.get(c_rnti)
        if ran_ue_id is None:
            raise KeyError(f"No RAN-UE-NGAP-ID for C-RNTI 0x{c_rnti:04x}")

        amf_ue_id = self.ran_id_to_amf_id.get(ran_ue_id)
        if amf_ue_id is None:
            raise ValueError(f"Cannot send InitialContextSetupResponse: no AMF-UE-NGAP-ID learned for RAN-UE-NGAP-ID {ran_ue_id}")

        pdu = encode_initial_context_setup_response(
            amf_ue_ngap_id=amf_ue_id,
            ran_ue_ngap_id=ran_ue_id,
        )
        await self._send_pdu(pdu, "InitialContextSetupResponse")


    async def send_ue_context_release_request(
        self,
        c_rnti: int,
        cause: Tuple[str, str] = ("radioNetwork", "user-inactivity"),
    ) -> None:
        """Transmit NGAP UEContextReleaseRequest to AMF (TS 38.413 §8.3.2)."""
        ran_ue_id = self.c_rnti_to_ran_id.get(c_rnti)
        if ran_ue_id is None:
            raise KeyError(f"No RAN-UE-NGAP-ID for C-RNTI 0x{c_rnti:04x}")

        amf_ue_id = self.ran_id_to_amf_id.get(ran_ue_id)
        if amf_ue_id is None:
            raise ValueError(f"No AMF-UE-NGAP-ID learned for RAN-UE-NGAP-ID {ran_ue_id}")

        pdu = encode_ue_context_release_request(
            amf_ue_ngap_id=amf_ue_id,
            ran_ue_ngap_id=ran_ue_id,
            cause=cause,
        )
        await self._send_pdu(pdu, "UEContextReleaseRequest")

    async def send_ue_context_release_complete(
        self,
        c_rnti: int,
        amf_ue_id: Optional[int] = None,
        ran_ue_id: Optional[int] = None,
    ) -> None:
        """Transmit NGAP UEContextReleaseComplete to AMF (TS 38.413 §8.3.3)."""
        if ran_ue_id is None:
            ran_ue_id = self.c_rnti_to_ran_id.get(c_rnti)
        if ran_ue_id is None:
            return

        if amf_ue_id is None:
            amf_ue_id = self.ran_id_to_amf_id.get(ran_ue_id)
        if amf_ue_id is None:
            return

        pdu = encode_ue_context_release_complete(
            amf_ue_ngap_id=amf_ue_id,
            ran_ue_ngap_id=ran_ue_id,
        )
        await self._send_pdu(pdu, "UEContextReleaseComplete")
        # Clean up associations
        self.c_rnti_to_ran_id.pop(c_rnti, None)
        self.ran_id_to_c_rnti.pop(ran_ue_id, None)
        self.ran_id_to_amf_id.pop(ran_ue_id, None)
        self.amf_id_to_ran_id.pop(amf_ue_id, None)

    async def send_handover_required(
        self,
        c_rnti: int,
        target_pci: int = 2,
        source_to_target_container: Optional[bytes] = None,
        handover_type: str = "intra5gs",
    ) -> None:
        """Transmit NGAP HandoverRequired to AMF (TS 38.413 §8.4.1)."""
        ran_ue_id = self.c_rnti_to_ran_id.get(c_rnti, c_rnti)
        amf_ue_id = self.ran_id_to_amf_id.get(ran_ue_id, 1)
        pdu = encode_handover_required(
            amf_ue_ngap_id=amf_ue_id,
            ran_ue_ngap_id=ran_ue_id,
            target_pci=target_pci,
            source_to_target_container=source_to_target_container,
            handover_type=handover_type,
        )
        await self._send_pdu(pdu, "HandoverRequired")

    async def send_handover_notify(
        self,
        c_rnti: int,
        target_pci: int = 2,
    ) -> None:
        """Transmit NGAP HandoverNotify to AMF (TS 38.413 §8.4.3)."""
        ran_ue_id = self.c_rnti_to_ran_id.get(c_rnti, c_rnti)
        amf_ue_id = self.ran_id_to_amf_id.get(ran_ue_id, 1)
        pdu = encode_handover_notify(
            amf_ue_ngap_id=amf_ue_id,
            ran_ue_ngap_id=ran_ue_id,
            target_pci=target_pci,
        )
        await self._send_pdu(pdu, "HandoverNotify")

    async def send_path_switch_request(
        self,
        c_rnti: int,
        pdu_session_id: int = 1,
        target_dl_ip: str = "127.0.0.3",
        target_dl_teid: Optional[bytes] = None,
        target_pci: int = 2,
        amf_ue_id: Optional[int] = None,
    ) -> None:
        """Transmit NGAP PathSwitchRequest to AMF (TS 38.413 §8.4.4)."""
        ran_ue_id = self.c_rnti_to_ran_id.get(c_rnti, c_rnti)
        if amf_ue_id is None:
            amf_ue_id = self.ran_id_to_amf_id.get(ran_ue_id, 1)
        if target_dl_teid is None:
            target_dl_teid = c_rnti.to_bytes(4, "big")
        pdu = encode_path_switch_request(
            ran_ue_ngap_id=ran_ue_id,
            amf_ue_ngap_id=amf_ue_id,
            pdu_sessions=[{
                "pdu_session_id": pdu_session_id,
                "target_dl_ip": target_dl_ip,
                "target_dl_teid": target_dl_teid,
                "qfi": 1,
            }],
            target_pci=target_pci,
        )
        await self._send_pdu(pdu, "PathSwitchRequest")
