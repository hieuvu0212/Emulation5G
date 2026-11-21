"""SMF N4 PFCP Client implementation (3GPP TS 29.244).

Manages PFCP Association Setup and Session Establishment with UPF over UDP 8805,
implements virtual-clock retransmission T1/N1, and tracks session contexts.
"""

import asyncio
import logging
import socket
import time
from typing import Any, Callable, Dict, List, Optional, Tuple
import uuid

from emu5g.common.trace import make_trace_event
from emu5g.pfcp.codec import (
    CAUSE_REQUEST_ACCEPTED,
    IE_CAUSE,
    IE_CREATED_PDR,
    IE_FSEID,
    IE_FTEID,
    IE_NODE_ID,
    IE_PDR_ID,
    OUTER_HEADER_REMOVAL_GTPU_UDP_IPV4,
    PFCP_ASSOCIATION_SETUP_RESP,
    PFCP_HEARTBEAT_RESP,
    PFCP_SESSION_ESTABLISHMENT_RESP,
    PFCP_SESSION_MODIFICATION_RESP,
    PFCP_SESSION_DELETION_RESP,
    PFCP_UDP_PORT,
    decode_pfcp,
    encode_association_setup_request,
    encode_heartbeat_request,
    encode_session_establishment_request,
    encode_session_modification_request,
    encode_session_deletion_request,
    find_sub_ie,
    get_header_info,
    get_ies,
    unix_to_ntp,
)
from emu5g.upf.rules import (
    APPLY_ACTION_BUFF,
    APPLY_ACTION_FORW,
    INTERFACE_ACCESS,
    INTERFACE_CORE,
)

logger = logging.getLogger(__name__)

SMF_DEFAULT_IP = "127.0.0.4"
SMF_DEFAULT_PORT = PFCP_UDP_PORT


class SmfN4Protocol(asyncio.DatagramProtocol):
    """Asyncio UDP datagram protocol for SMF N4 interface."""

    def __init__(self, client: "SmfN4Client") -> None:
        self.client = client
        self.transport: Optional[asyncio.DatagramTransport] = None

    def connection_made(self, transport: asyncio.BaseTransport) -> None:
        self.transport = transport  # type: ignore[assignment]
        self.client.transport = self.transport

    def datagram_received(self, data: bytes, addr: Tuple[str, int]) -> None:
        self.client.handle_datagram(data, addr)

    def error_received(self, exc: Exception) -> None:
        logger.warning("SMF N4 UDP error received: %s", exc)

    def connection_lost(self, exc: Optional[Exception]) -> None:
        self.client.transport = None


class SmfN4Client:
    """PFCP N4 Client for SMF."""

    def __init__(
        self,
        smf_ip: str = SMF_DEFAULT_IP,
        smf_port: int = SMF_DEFAULT_PORT,
        upf_ip: str = "127.0.0.7",
        upf_port: int = PFCP_UDP_PORT,
        node_id: Optional[str] = None,
        clock: Optional[Any] = None,
        run_id: Optional[str] = None,
        trace_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
        t1_ms: int = 3000,
        n1: int = 3,
        real_timeout_s: float = 10.0,
    ) -> None:
        self.smf_ip = smf_ip
        self.smf_port = smf_port
        self.upf_ip = upf_ip
        self.upf_port = upf_port
        self.node_id = node_id or smf_ip
        self.clock = clock
        self.run_id = run_id or str(uuid.uuid4())
        self.trace_callback = trace_callback
        self.t1_ms = t1_ms
        self.n1 = n1
        self.real_timeout_s = real_timeout_s

        # Sequence numbers and IDs
        self._seq_num = 1
        self._next_cp_seid = 1001
        self.recovery_time_stamp = unix_to_ntp(time.time())

        # State
        self.associated = False
        self.upf_node_id: Optional[str] = None
        self.upf_recovery_time_stamp: Optional[int] = None
        self.sessions: Dict[int, Dict[str, Any]] = {}  # CP SEID -> session info
        self.pending_requests: Dict[int, asyncio.Future[Any]] = {}
        self.session_report_callback: Optional[Callable[..., Any]] = None

        self.transport: Optional[asyncio.DatagramTransport] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._running = False

    def _next_seq(self) -> int:
        seq = self._seq_num
        self._seq_num = (self._seq_num + 1) & 0xFFFFFF
        if self._seq_num == 0:
            self._seq_num = 1
        return seq

    async def start(self) -> None:
        """Bind SMF UDP port for PFCP communication."""
        self._running = True
        self._loop = asyncio.get_running_loop()
        await self._loop.create_datagram_endpoint(
            lambda: SmfN4Protocol(self),
            local_addr=(self.smf_ip, self.smf_port),
        )
        logger.info("SMF N4 client listening on %s:%d", self.smf_ip, self.smf_port)
        try:
            await self.setup_association()
        except Exception as e:
            logger.debug("SMF N4 auto-setup association deferred/failed: %s", e)

    async def stop(self) -> None:
        """Close SMF transport and cancel pending futures."""
        self._running = False
        for seq, fut in list(self.pending_requests.items()):
            if not fut.done():
                fut.cancel()
        self.pending_requests.clear()
        if self.transport and not self.transport.is_closing():
            self.transport.close()
        self.transport = None
        await asyncio.sleep(0.05)

    def _emit_trace(
        self,
        name: str,
        raw_bytes: bytes,
    ) -> None:
        """Emit trace event for an outgoing PFCP packet."""
        if not self.trace_callback:
            return
        ts_ms = self.clock.now_ms() if self.clock else 0
        event = make_trace_event(
            run_id=self.run_id,
            ts_sim_ms=ts_ms,
            src="SMF",
            dst="UPF",
            kind="msg",
            name=name,
            proto="pfcp",
            iface="N4",
            raw_hex=raw_bytes.hex(),
            l4={"src": f"{self.smf_ip}:{self.smf_port}", "dst": f"{self.upf_ip}:{self.upf_port}"},
        )
        try:
            self.trace_callback(event)
        except Exception as exc:
            logger.warning("Failed to emit SMF PFCP trace event: %s", exc)

    def _send(self, data: bytes, msg_name: str) -> None:
        """Send datagram to configured UPF address."""
        if self.transport and not self.transport.is_closing():
            self.transport.sendto(data, (self.upf_ip, self.upf_port))
            self._emit_trace(msg_name, data)

    def handle_datagram(self, data: bytes, addr: Tuple[str, int]) -> None:
        """Receive and process responses from UPF."""
        msg, err = decode_pfcp(data)
        if err or msg is None:
            logger.warning("SMF received invalid PFCP packet from %s: %s", addr, err)
            return

        hdr = get_header_info(msg)
        seq_num = hdr["seq_num"]

        if hdr.get("msg_type") == 56:
            from emu5g.pfcp.codec import encode_session_report_response, CAUSE_REQUEST_ACCEPTED
            resp_b = encode_session_report_response(
                seid=hdr.get("seid", 0),
                seq_num=seq_num,
                cause=CAUSE_REQUEST_ACCEPTED,
            )
            self._send(resp_b, "PFCP Session Report Response")
            cb = getattr(self, "session_report_callback", None)
            if cb:
                if asyncio.iscoroutinefunction(cb):
                    asyncio.create_task(cb(hdr.get("seid", 0), msg))
                else:
                    cb(hdr.get("seid", 0), msg)
            return

        fut = self.pending_requests.get(seq_num)
        if fut and not fut.done():
            fut.set_result(msg)
        else:
            logger.debug("Received unsolicited or timed out PFCP response (seq=%d)", seq_num)

    async def _send_with_retry(
        self,
        build_payload_func: Callable[[int], bytes],
        msg_name: str,
    ) -> Any:
        """Send a PFCP request with T1/N1 retransmissions using virtual clock or asyncio fallback."""
        if not self._loop:
            self._loop = asyncio.get_running_loop()

        seq_num = self._next_seq()
        payload = build_payload_func(seq_num)

        fut: asyncio.Future[Any] = self._loop.create_future()
        self.pending_requests[seq_num] = fut

        try:
            for attempt in range(self.n1 + 1):
                logger.debug("Sending %s (seq=%d, attempt=%d/%d)", msg_name, seq_num, attempt + 1, self.n1 + 1)
                self._send(payload, msg_name)

                # Wait for response up to T1 (virtual time or fallback sleep)
                if self.clock and hasattr(self.clock, "call_later"):
                    # Use virtual clock
                    timer_expired = False

                    def _on_virtual_timeout() -> None:
                        nonlocal timer_expired
                        timer_expired = True

                    handle = self.clock.call_later(self.t1_ms, _on_virtual_timeout)
                    start_real = time.time()

                    while not fut.done() and not timer_expired:
                        # Safety check against infinite loops
                        if time.time() - start_real > self.real_timeout_s:
                            break
                        await asyncio.sleep(0.01)

                    if handle and hasattr(handle, "cancel"):
                        handle.cancel()
                else:
                    # Use standard real-time sleep
                    try:
                        timeout_sec = self.t1_ms / 1000.0
                        return await asyncio.wait_for(asyncio.shield(fut), timeout=timeout_sec)
                    except asyncio.TimeoutError:
                        pass

                if fut.done():
                    return fut.result()

            raise TimeoutError(f"PFCP request {msg_name} (seq={seq_num}) timed out after {self.n1 + 1} attempts")
        finally:
            self.pending_requests.pop(seq_num, None)

    async def setup_association(self) -> bool:
        """Perform PFCP Association Setup procedure (TS 29.244 §6.2.6)."""
        if self.associated:
            return True
        logger.info("Initiating PFCP Association Setup to UPF %s:%d", self.upf_ip, self.upf_port)

        def _build(seq: int) -> bytes:
            return encode_association_setup_request(
                seq_num=seq,
                node_id=self.node_id,
                recovery_time_stamp=self.recovery_time_stamp,
            )

        resp_msg = await self._send_with_retry(_build, "PFCP Association Setup Request")
        hdr = get_header_info(resp_msg)
        if hdr["msg_type"] != PFCP_ASSOCIATION_SETUP_RESP:
            raise RuntimeError(f"Unexpected PFCP response type: {hdr['msg_type']}")

        ies = get_ies(resp_msg)
        cause_val = None
        upf_node = None
        upf_rec_ts = None

        for item in ies:
            if item["type"] == IE_CAUSE:
                cause_val = item["data"].get_val()
            elif item["type"] == IE_NODE_ID:
                upf_node = socket.inet_ntoa(item["data"]["Val"].to_bytes())
            elif item["type"] == 96:
                upf_rec_ts = item["data"]["Val"].get_val()

        if cause_val != CAUSE_REQUEST_ACCEPTED:
            raise RuntimeError(f"PFCP Association rejected by UPF with cause: {cause_val}")

        self.associated = True
        self.upf_node_id = upf_node or self.upf_ip
        self.upf_recovery_time_stamp = upf_rec_ts
        logger.info("PFCP Association established successfully with UPF %s", self.upf_node_id)
        return True

    async def establish_session(
        self,
        ue_ip: str = "10.45.0.2",
        dnn: str = "internet",
        qfi: int = 1,
        dl_mbps: int = 100,
        ul_mbps: int = 100,
    ) -> Dict[str, Any]:
        """Perform PFCP Session Establishment procedure (TS 29.244 §7.5.2)."""
        if not self.associated:
            raise RuntimeError("PFCP Association not established; call setup_association() first")

        cp_seid = self._next_cp_seid
        self._next_cp_seid += 1

        # Build UL and DL PDRs
        pdr_list = [
            # PDR 1: Uplink
            {
                "pdr_id": 1,
                "precedence": 100,
                "pdi": {
                    "source_interface": INTERFACE_ACCESS,
                    "choose_fteid": True,
                    "network_instance": dnn,
                    "ue_ip": ue_ip,
                    "sd": 0,  # Source UE IP
                },
                "outer_header_removal": OUTER_HEADER_REMOVAL_GTPU_UDP_IPV4,
                "far_id": 1,
                "qer_id": 1,
            },
            # PDR 2: Downlink
            {
                "pdr_id": 2,
                "precedence": 100,
                "pdi": {
                    "source_interface": INTERFACE_CORE,
                    "ue_ip": ue_ip,
                    "sd": 1,  # Destination UE IP
                },
                "far_id": 2,
                "qer_id": 1,
            },
        ]

        # Build UL and DL FARs
        far_list = [
            # FAR 1: Uplink (Forward to Core)
            {
                "far_id": 1,
                "apply_action": {"FORW": 1},
                "forwarding_parameters": {"destination_interface": INTERFACE_CORE},
            },
            # FAR 2: Downlink (Buffer until gNB TEID is known)
            {
                "far_id": 2,
                "apply_action": {"BUFF": 1},
            },
        ]

        # Build QER 1
        qer_list = [
            {
                "qer_id": 1,
                "ul_gate": 0,
                "dl_gate": 0,
                "mbr": (ul_mbps * 1_000_000, dl_mbps * 1_000_000),
                "qfi": qfi,
            }
        ]

        def _build(seq: int) -> bytes:
            return encode_session_establishment_request(
                seq_num=seq,
                seid=0,  # 0 in Request per §7.2.2.4.2
                node_id=self.node_id,
                cp_fseid=(cp_seid, self.smf_ip),
                pdr_list=pdr_list,
                far_list=far_list,
                qer_list=qer_list,
            )

        resp_msg = await self._send_with_retry(_build, "PFCP Session Establishment Request")
        hdr = get_header_info(resp_msg)
        if hdr["msg_type"] != PFCP_SESSION_ESTABLISHMENT_RESP:
            raise RuntimeError(f"Unexpected PFCP response type: {hdr['msg_type']}")

        ies = get_ies(resp_msg)
        cause_val = None
        up_seid = None
        allocated_teid = None

        for item in ies:
            itype = item["type"]
            data = item["data"]
            if itype == IE_CAUSE:
                cause_val = data.get_val()
            elif itype == IE_FSEID:
                up_seid = data["SEID"].get_val()
            elif itype == IE_CREATED_PDR:
                fteid_data = find_sub_ie(data, 21)
                if fteid_data and fteid_data["V4"].get_val():
                    allocated_teid = fteid_data["TEID"].get_val()

        if cause_val != CAUSE_REQUEST_ACCEPTED:
            raise RuntimeError(f"PFCP Session Establishment rejected with cause: {cause_val}")

        if up_seid is None or allocated_teid is None:
            raise RuntimeError(f"PFCP Session Establishment response missing UP F-SEID or allocated TEID")

        session_info = {
            "cp_seid": cp_seid,
            "up_seid": up_seid,
            "allocated_teid": allocated_teid,
            "upf_ip": self.upf_ip,
            "ue_ip": ue_ip,
            "dnn": dnn,
            "qfi": qfi,
        }
        self.sessions[cp_seid] = session_info
        logger.info(
            "PFCP Session established: CP_SEID=0x%016x, UP_SEID=0x%016x, TEID=0x%08x, UE_IP=%s",
            cp_seid,
            up_seid,
            allocated_teid,
            ue_ip,
        )
        return session_info

    async def modify_session_dl_far(
        self,
        cp_seid: int,
        up_seid: int,
        gnb_teid_dl: int,
        gnb_ip: str = "127.0.0.2",
        far_id: int = 2,
        apply_action_forw: bool = True,
    ) -> Dict[str, Any]:
        """Send PFCP Session Modification Request to update DL FAR with gNB TEID."""
        if apply_action_forw:
            update_far = {
                "far_id": far_id,
                "apply_action": {"FORW": 1},
                "update_forwarding_parameters": {
                    "destination_interface": INTERFACE_ACCESS,
                    "outer_header_creation": {
                        "teid": gnb_teid_dl,
                        "ipv4": gnb_ip,
                    },
                },
            }
        else:
            update_far = {
                "far_id": far_id,
                "apply_action": {"BUFF": 1, "NOCP": 1},
            }

        def _build(seq: int) -> bytes:
            return encode_session_modification_request(
                seq_num=seq,
                seid=up_seid,
                node_id=self.node_id,
                update_far_list=[update_far],
            )

        resp_msg = await self._send_with_retry(_build, "PFCP Session Modification Request")
        hdr = get_header_info(resp_msg)
        if hdr["msg_type"] != PFCP_SESSION_MODIFICATION_RESP:
            raise RuntimeError(f"Unexpected PFCP response type: {hdr['msg_type']}")

        ies = get_ies(resp_msg)
        cause_val = None
        for item in ies:
            if item["type"] == IE_CAUSE:
                cause_val = item["data"].get_val()

        if cause_val != CAUSE_REQUEST_ACCEPTED:
            raise RuntimeError(f"PFCP Session Modification rejected with cause: {cause_val}")

        if cp_seid in self.sessions:
            self.sessions[cp_seid]["gnb_teid_dl"] = gnb_teid_dl
            self.sessions[cp_seid]["gnb_ip"] = gnb_ip

        logger.info(
            "PFCP Session modified: CP_SEID=0x%016x, UP_SEID=0x%016x, gNB_TEID=0x%08x",
            cp_seid,
            up_seid,
            gnb_teid_dl,
        )
        return {"cp_seid": cp_seid, "up_seid": up_seid, "gnb_teid_dl": gnb_teid_dl}

    async def modify_session_qer(
        self,
        cp_seid: int,
        up_seid: int,
        dl_mbps: int = 200,
        ul_mbps: int = 100,
        qer_id: int = 1,
    ) -> Dict[str, Any]:
        """Send PFCP Session Modification Request to update QER MBR on UPF."""
        update_qer = {
            "qer_id": qer_id,
            "mbr": (ul_mbps * 1_000_000, dl_mbps * 1_000_000),
        }

        def _build(seq: int) -> bytes:
            return encode_session_modification_request(
                seq_num=seq,
                seid=up_seid,
                node_id=self.node_id,
                update_qer_list=[update_qer],
            )

        resp_msg = await self._send_with_retry(_build, "PFCP Session Modification Request (QER)")
        hdr = get_header_info(resp_msg)
        if hdr["msg_type"] != PFCP_SESSION_MODIFICATION_RESP:
            raise RuntimeError(f"Unexpected PFCP response type: {hdr['msg_type']}")

        return {"cp_seid": cp_seid, "up_seid": up_seid, "dl_mbps": dl_mbps, "ul_mbps": ul_mbps}

    async def delete_session(
        self,
        cp_seid: int,
        up_seid: int,
    ) -> None:
        """Send PFCP Session Deletion Request to remove session context on UPF."""
        def _build(seq: int) -> bytes:
            return encode_session_deletion_request(
                seq_num=seq,
                seid=up_seid,
                node_id=self.node_id,
            )

        resp_msg = await self._send_with_retry(_build, "PFCP Session Deletion Request")
        hdr = get_header_info(resp_msg)
        if hdr["msg_type"] != PFCP_SESSION_DELETION_RESP:
            raise RuntimeError(f"Unexpected PFCP response type: {hdr['msg_type']}")

        self.sessions.pop(cp_seid, None)
        logger.info("PFCP Session deleted: CP_SEID=0x%016x, UP_SEID=0x%016x", cp_seid, up_seid)
