"""UPF N4 PFCP Server implementation (3GPP TS 29.244).

Listens on UDP port 8805, handles Association Setup, Heartbeat, and Session
Establishment procedures, manages SessionContext (PDR, FAR, QER), and
enforces security constraints and duplicate request deduplication.
"""

import asyncio
import logging
import socket
import time
from typing import Any, Callable, Dict, List, Optional, Tuple
import uuid

from emu5g.common.ids import IdAllocator
from emu5g.common.trace import make_trace_event
from emu5g.pfcp.codec import (
    CAUSE_MANDATORY_IE_MISSING,
    CAUSE_NO_ESTABLISHED_PFCP_ASSOCIATION,
    CAUSE_REQUEST_ACCEPTED,
    CAUSE_RULE_CREATION_MODIFICATION_FAILURE,
    CAUSE_SESSION_CONTEXT_NOT_FOUND,
    IE_CREATE_FAR,
    IE_CREATE_PDR,
    IE_CREATE_QER,
    IE_FAR_ID,
    IE_FSEID,
    IE_NODE_ID,
    IE_OFFENDING_IE,
    IE_PDI,
    IE_PDR_ID,
    IE_QER_ID,
    IE_GBR,
    IE_RECOVERY_TIME_STAMP,
    IE_REMOVE_FAR,
    IE_REMOVE_PDR,
    IE_REMOVE_QER,
    IE_SOURCE_INTERFACE,
    PFCP_ASSOCIATION_SETUP_REQ,
    PFCP_HEARTBEAT_REQ,
    PFCP_SESSION_DELETION_REQ,
    PFCP_SESSION_DELETION_RESP,
    PFCP_SESSION_ESTABLISHMENT_REQ,
    PFCP_SESSION_MODIFICATION_REQ,
    PFCP_SESSION_MODIFICATION_RESP,
    PFCP_UDP_PORT,
    decode_pfcp,
    encode_association_setup_response,
    encode_heartbeat_response,
    encode_session_deletion_response,
    encode_session_establishment_response,
    encode_session_modification_response,
    find_all_sub_ies,
    find_sub_ie,
    get_header_info,
    get_ies,
    unix_to_ntp,
)
from emu5g.upf.rules import (
    APPLY_ACTION_BUFF,
    APPLY_ACTION_FORW,
    FAR,
    MAX_PDRS_PER_SESSION,
    PDI,
    PDR,
    QER,
    ForwardingParameters,
    SessionContext,
)

logger = logging.getLogger(__name__)


class MandatoryIeMissingError(Exception):
    """Raised when a mandatory PFCP IE is missing."""

    def __init__(self, ie_type: int) -> None:
        super().__init__(f"Mandatory IE {ie_type} missing")
        self.ie_type = ie_type

UPF_DEFAULT_IP = "127.0.0.7"
UPF_DEFAULT_PORT = PFCP_UDP_PORT


class UpfN4Protocol(asyncio.DatagramProtocol):
    """Asyncio UDP datagram protocol for UPF N4 interface."""

    def __init__(self, server: "UpfN4Server") -> None:
        self.server = server
        self.transport: Optional[asyncio.DatagramTransport] = None

    def connection_made(self, transport: asyncio.BaseTransport) -> None:
        self.transport = transport  # type: ignore[assignment]
        self.server.transport = self.transport

    def datagram_received(self, data: bytes, addr: Tuple[str, int]) -> None:
        self.server.handle_datagram(data, addr)

    def error_received(self, exc: Exception) -> None:
        logger.warning("UPF N4 UDP error received: %s", exc)

    def connection_lost(self, exc: Optional[Exception]) -> None:
        self.server.transport = None


class UpfN4Server:
    """PFCP N4 Server for UPF."""

    def __init__(
        self,
        ip: str = UPF_DEFAULT_IP,
        port: int = UPF_DEFAULT_PORT,
        node_id: Optional[str] = None,
        clock: Optional[Any] = None,
        run_id: Optional[str] = None,
        trace_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
        recovery_time_stamp: Optional[int] = None,
        cache_timeout_ms: int = 15000,
    ) -> None:
        self.ip = ip
        self.port = port
        self.node_id = node_id or ip
        self.clock = clock
        self.run_id = run_id or str(uuid.uuid4())
        self.trace_callback = trace_callback

        # NTP timestamp of UPF startup
        self.recovery_time_stamp = (
            recovery_time_stamp if recovery_time_stamp is not None else unix_to_ntp(time.time())
        )

        # State management
        self.associated_nodes: Dict[str, int] = {}  # node_id -> peer recovery_time_stamp
        self.associated_peers: Dict[str, str] = {}  # peer_ip -> peer_node_id
        self.sessions: Dict[int, SessionContext] = {}
        self.n3_server: Optional[Any] = None
        self.last_peer_addr: Tuple[str, int] = ("127.0.0.4", 8805)  # UP SEID -> SessionContext
        self.sessions_by_cp_seid: Dict[Tuple[str, int], int] = {}  # (cp_node_id, cp_seid) -> UP SEID
        self.retrans_cache: Dict[Tuple[str, int, int], Tuple[bytes, float]] = {}  # (peer_ip, peer_port, seq_num) -> (cached_bytes, expire_ts_ms)
        self.cache_timeout_ms: int = cache_timeout_ms
        self._next_seq_num: int = 1

        # Identifiers allocators (TS 29.244 §5.2)
        self.up_seid_allocator = IdAllocator("up_seid", start=2001, max_val=(1 << 64) - 1)
        self.teid_allocator = IdAllocator("teid", start=5001, max_val=(1 << 32) - 1)

        self.transport: Optional[asyncio.DatagramTransport] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._running = False

    async def start(self) -> None:
        """Start listening on UDP socket."""
        self._running = True
        self._loop = asyncio.get_running_loop()
        transport, _ = await self._loop.create_datagram_endpoint(
            lambda: UpfN4Protocol(self),
            local_addr=(self.ip, self.port),
        )
        if self.port == 0:
            self.port = transport.get_extra_info("sockname")[1]
        logger.info("UPF N4 server listening on %s:%d", self.ip, self.port)

    async def stop(self) -> None:
        """Stop listening and close transport."""
        self._running = False
        if self.transport and not self.transport.is_closing():
            self.transport.close()
        self.transport = None
        await asyncio.sleep(0.05)

    def _emit_trace(
        self,
        name: str,
        raw_bytes: bytes,
        peer_addr: Tuple[str, int],
    ) -> None:
        """Emit trace event for an outgoing PFCP packet."""
        if not self.trace_callback:
            return
        ts_ms = self.clock.now_ms() if self.clock else 0
        peer_ip, peer_port = peer_addr
        event = make_trace_event(
            run_id=self.run_id,
            ts_sim_ms=ts_ms,
            src="UPF",
            dst="SMF",
            kind="msg",
            name=name,
            proto="pfcp",
            iface="N4",
            raw_hex=raw_bytes.hex(),
            l4={"src": f"{self.ip}:{self.port}", "dst": f"{peer_ip}:{peer_port}"},
        )
        try:
            self.trace_callback(event)
        except Exception as exc:
            logger.warning("Failed to emit PFCP trace event: %s", exc)

    def _send(self, data: bytes, addr: Tuple[str, int], msg_name: str) -> None:
        """Send datagram to destination address."""
        if self.transport and not self.transport.is_closing():
            self.transport.sendto(data, addr)
            self._emit_trace(msg_name, data, addr)

    def _purge_expired_cache(self, now_ms: float) -> None:
        """Purge entries from retrans_cache that have expired."""
        expired = [k for k, v in self.retrans_cache.items() if now_ms >= v[1]]
        for k in expired:
            del self.retrans_cache[k]

    def handle_datagram(self, data: bytes, addr: Tuple[str, int]) -> None:
        """Parse incoming PFCP packet and dispatch to appropriate handler."""
        msg, err = decode_pfcp(data)
        if err or msg is None:
            logger.warning("UPF received invalid PFCP packet from %s: %s", addr, err)
            return

        hdr = get_header_info(msg)
        msg_type = hdr["msg_type"]
        seq_num = hdr["seq_num"]
        peer_ip = addr[0]
        peer_port = addr[1]
        cache_key = (peer_ip, peer_port, seq_num)
        now_ms = self.clock.now_ms() if self.clock else int(time.time() * 1000)

        # 1. Association Setup Request (TS 29.244 §7.4.4.1)
        if msg_type == PFCP_ASSOCIATION_SETUP_REQ:
            self._handle_association_setup_request(msg, hdr, addr)

        # 2. Heartbeat Request (TS 29.244 §7.4.2.1)
        elif msg_type == PFCP_HEARTBEAT_REQ:
            self._handle_heartbeat_request(msg, hdr, addr)

        # 3. Session Establishment Request (TS 29.244 §7.5.2.1)
        elif msg_type == PFCP_SESSION_ESTABLISHMENT_REQ:
            self._handle_session_establishment_request(msg, hdr, addr)

        # 3b. Session Report Response
        elif msg_type == 57:
            return

        # 4. Other Session Messages with unknown SEID
        elif hdr["s_flag"]:
            seid = hdr["seid"]
            if peer_ip not in self.associated_peers:
                logger.warning("Rejecting session message from unassociated IP %s", peer_ip)
                if msg_type == PFCP_SESSION_MODIFICATION_REQ:
                    resp_bytes = encode_session_modification_response(
                        seq_num=seq_num,
                        seid=seid,
                        node_id=self.node_id,
                        cause=CAUSE_NO_ESTABLISHED_PFCP_ASSOCIATION,
                    )
                elif msg_type == PFCP_SESSION_DELETION_REQ:
                    resp_bytes = encode_session_deletion_response(
                        seq_num=seq_num,
                        seid=seid,
                        node_id=self.node_id,
                        cause=CAUSE_NO_ESTABLISHED_PFCP_ASSOCIATION,
                    )
                else:
                    resp_bytes = encode_session_establishment_response(
                        seq_num=seq_num,
                        seid=seid,
                        node_id=self.node_id,
                        cause=CAUSE_NO_ESTABLISHED_PFCP_ASSOCIATION,
                    )
                self._send(resp_bytes, addr, "PFCP Session Response (No Association)")
                return

            if seid not in self.sessions:
                logger.warning("UPF received session message for unknown UP SEID 0x%016x from %s", seid, addr)
                # Reply with Cause 65: Session context not found
                if msg_type == PFCP_SESSION_MODIFICATION_REQ:
                    resp_bytes = encode_session_modification_response(
                        seq_num=seq_num,
                        seid=seid,
                        node_id=self.node_id,
                        cause=CAUSE_SESSION_CONTEXT_NOT_FOUND,
                    )
                    self._send(resp_bytes, addr, "PFCP Session Modification Response (Context Not Found)")
                elif msg_type == PFCP_SESSION_DELETION_REQ:
                    resp_bytes = encode_session_deletion_response(
                        seq_num=seq_num,
                        seid=seid,
                        node_id=self.node_id,
                        cause=CAUSE_SESSION_CONTEXT_NOT_FOUND,
                    )
                    self._send(resp_bytes, addr, "PFCP Session Deletion Response (Context Not Found)")
                else:
                    resp_bytes = encode_session_establishment_response(
                        seq_num=seq_num,
                        seid=seid,
                        node_id=self.node_id,
                        cause=CAUSE_SESSION_CONTEXT_NOT_FOUND,
                    )
                    self._send(resp_bytes, addr, "PFCP Session Establishment Response (Context Not Found)")
            elif msg_type == PFCP_SESSION_MODIFICATION_REQ:
                sess = self.sessions.get(seid)
                if sess:
                    ies = get_ies(msg)
                    for pdr_data in find_all_sub_ies(ies, IE_CREATE_PDR):
                        sess.add_pdr(self._parse_pdr_ie(pdr_data, sess.allocated_teid or 0))
                    for far_data in find_all_sub_ies(ies, IE_CREATE_FAR):
                        sess.add_far(self._parse_far_ie(far_data))
                    for qer_data in find_all_sub_ies(ies, IE_CREATE_QER):
                        sess.add_qer(self._parse_qer_ie(qer_data))
                    for r_pdr in find_all_sub_ies(ies, IE_REMOVE_PDR):
                        pid_ie = find_sub_ie(r_pdr, IE_PDR_ID)
                        if pid_ie is not None:
                            sess.remove_pdr(pid_ie["Val"].get_val())
                    for r_far in find_all_sub_ies(ies, IE_REMOVE_FAR):
                        fid_ie = find_sub_ie(r_far, IE_FAR_ID)
                        if fid_ie is not None:
                            sess.remove_far(fid_ie["Val"].get_val())
                    for r_qer in find_all_sub_ies(ies, IE_REMOVE_QER):
                        qid_ie = find_sub_ie(r_qer, IE_QER_ID)
                        if qid_ie is not None:
                            sess.remove_qer(qid_ie["Val"].get_val())

                    for ufar_data in find_all_sub_ies(ies, 10):  # IE_UPDATE_FAR
                        far_id_ie = find_sub_ie(ufar_data, 108)
                        far_id = far_id_ie["Val"].get_val() if far_id_ie else 2
                        far = sess.fars.get(far_id)
                        if far:
                            action_ie = find_sub_ie(ufar_data, 44)
                            if action_ie:
                                far.apply_action = self._parse_apply_action(action_ie)
                            ufp_ie = find_sub_ie(ufar_data, 11)  # IE_UPDATE_FORWARDING_PARAMETERS
                            if ufp_ie:
                                far.forwarding_parameters = self._parse_forwarding_parameters(ufp_ie)

                    for uqer_data in find_all_sub_ies(ies, 14):  # IE_UPDATE_QER
                        qer_id_ie = find_sub_ie(uqer_data, 109)
                        qer_id = qer_id_ie["Val"].get_val() if qer_id_ie else 1
                        qer = sess.qers.get(qer_id)
                        if qer:
                            mbr_ie = find_sub_ie(uqer_data, 26)
                            if mbr_ie:
                                qer.mbr = (mbr_ie["UL"].get_val(), mbr_ie["DL"].get_val())
                            gbr_ie = find_sub_ie(uqer_data, IE_GBR)
                            if gbr_ie:
                                qer.gbr = (gbr_ie["UL"].get_val(), gbr_ie["DL"].get_val())
                            gate_ie = find_sub_ie(uqer_data, 25)
                            if gate_ie:
                                qer.gate_status = (gate_ie["ULGate"].get_val(), gate_ie["DLGate"].get_val())
                            qfi_ie = find_sub_ie(uqer_data, 124)
                            if qfi_ie:
                                qer.qfi = qfi_ie["QFI"].get_val()

                    if getattr(self, "n3_server", None):
                        for far in sess.fars.values():
                            if (far.apply_action & 2) and far.forwarding_parameters and far.forwarding_parameters.outer_header_creation:
                                self.n3_server.flush_buffered_packets(sess)

                    resp_bytes = encode_session_modification_response(
                        seq_num=seq_num,
                        seid=sess.cp_seid,
                        node_id=self.node_id,
                        cause=CAUSE_REQUEST_ACCEPTED,
                    )
                    self.retrans_cache[cache_key] = (resp_bytes, now_ms + self.cache_timeout_ms)
                    self._send(resp_bytes, addr, "PFCP Session Modification Response")
            elif msg_type == PFCP_SESSION_DELETION_REQ:
                sess = self.sessions.pop(seid, None)
                if sess:
                    self.sessions_by_cp_seid.pop((sess.cp_node_id, sess.cp_seid), None)
                    self.up_seid_allocator.release(sess.up_seid)
                    if sess.allocated_teid:
                        self.teid_allocator.release(sess.allocated_teid)
                resp_bytes = encode_session_deletion_response(
                    seq_num=seq_num,
                    seid=sess.cp_seid if sess else 0,
                    node_id=self.node_id,
                    cause=CAUSE_REQUEST_ACCEPTED,
                )
                self.retrans_cache[cache_key] = (resp_bytes, now_ms + self.cache_timeout_ms)
                self._send(resp_bytes, addr, "PFCP Session Deletion Response")
        else:
            logger.warning("UPF received unhandled PFCP message type %d from %s", msg_type, addr)

    def _handle_association_setup_request(
        self,
        msg: Any,
        hdr: Dict[str, Any],
        addr: Tuple[str, int],
    ) -> None:
        """Handle PFCP Association Setup Request."""
        seq_num = hdr["seq_num"]
        peer_ip = addr[0]
        peer_port = addr[1]
        cache_key = (peer_ip, peer_port, seq_num)

        now_ms = self.clock.now_ms() if self.clock else int(time.time() * 1000)
        self._purge_expired_cache(now_ms)
        self.last_peer_addr = addr

        ies = get_ies(msg)
        node_id_data = None
        recovery_ts = 0

        for item in ies:
            if item["type"] == IE_NODE_ID:
                raw_ip = item["data"]["Val"].to_bytes()
                node_id_data = socket.inet_ntoa(raw_ip)
            elif item["type"] == IE_RECOVERY_TIME_STAMP:
                recovery_ts = item["data"]["Val"].get_val()

        peer_node_id = node_id_data or peer_ip

        # If already associated with this Node ID and a new Association Setup Request is received,
        # peer has restarted or re-associated: clear all sessions and response cache for this peer (TS 29.244 §6.2.6, §19A).
        if peer_node_id in self.associated_nodes or peer_ip in self.associated_peers:
            prev_rts = self.associated_nodes.get(peer_node_id, self.associated_nodes.get(peer_ip, 0))
            if recovery_ts == prev_rts and cache_key in self.retrans_cache:
                logger.info("Resending cached Association Setup Response to %s (seq=%d)", addr, seq_num)
                self._send(self.retrans_cache[cache_key][0], addr, "PFCP Association Setup Response (Retransmission)")
                return

            logger.info(
                "Peer %s re-associated (RTS=%d); clearing existing sessions and response cache",
                peer_node_id,
                recovery_ts,
            )
            sessions_to_del = [sid for sid, sess in list(self.sessions.items()) if sess.cp_node_id in (peer_node_id, peer_ip)]
            for sid in sessions_to_del:
                sess = self.sessions.pop(sid, None)
                if sess:
                    self.sessions_by_cp_seid.pop((sess.cp_node_id, sess.cp_seid), None)
                    self.up_seid_allocator.release(sess.up_seid)
                    if sess.allocated_teid:
                        self.teid_allocator.release(sess.allocated_teid)
            cache_to_del = [k for k in list(self.retrans_cache.keys()) if k[0] == peer_ip]
            for k in cache_to_del:
                del self.retrans_cache[k]

        elif cache_key in self.retrans_cache:
            logger.info("Resending cached Association Setup Response to %s (seq=%d)", addr, seq_num)
            self._send(self.retrans_cache[cache_key][0], addr, "PFCP Association Setup Response (Retransmission)")
            return

        self.associated_nodes[peer_node_id] = recovery_ts
        self.associated_peers[peer_ip] = peer_node_id
        logger.info("PFCP Association established with Node ID: %s (peer recovery ts: %d)", peer_node_id, recovery_ts)

        resp_bytes = encode_association_setup_response(
            seq_num=seq_num,
            node_id=self.node_id,
            cause=CAUSE_REQUEST_ACCEPTED,
            recovery_time_stamp=self.recovery_time_stamp,
        )
        self.retrans_cache[cache_key] = (resp_bytes, now_ms + self.cache_timeout_ms)
        self._send(resp_bytes, addr, "PFCP Association Setup Response")

    def _handle_heartbeat_request(
        self,
        msg: Any,
        hdr: Dict[str, Any],
        addr: Tuple[str, int],
    ) -> None:
        """Handle PFCP Heartbeat Request."""
        seq_num = hdr["seq_num"]
        resp_bytes = encode_heartbeat_response(seq_num, self.recovery_time_stamp)
        self._send(resp_bytes, addr, "PFCP Heartbeat Response")

    @staticmethod
    def _parse_apply_action(action_ie: Any) -> int:
        act_val = 0
        oct1 = action_ie["Octet1"]
        if hasattr(oct1, "__getitem__"):
            if oct1["DROP"].get_val():
                act_val |= 1
            if oct1["FORW"].get_val():
                act_val |= APPLY_ACTION_FORW
            if oct1["BUFF"].get_val():
                act_val |= APPLY_ACTION_BUFF
        else:
            act_val = oct1.get_val() if hasattr(oct1, "get_val") else APPLY_ACTION_FORW
        return act_val

    @staticmethod
    def _parse_forwarding_parameters(fp_ie: Any) -> ForwardingParameters:
        dest_if_ie = find_sub_ie(fp_ie, 42)
        dest_if = dest_if_ie["Val"].get_val() if dest_if_ie else 0
        ohc_ie = find_sub_ie(fp_ie, 84)  # IE_OUTER_HEADER_CREATION
        ohc_data = None
        if ohc_ie is not None:
            teid = ohc_ie["TEID"].get_val()
            ip_str = socket.inet_ntoa(ohc_ie["IPv4Addr"].to_bytes())
            ohc_data = {"teid": teid, "ipv4": ip_str}
        return ForwardingParameters(destination_interface=dest_if, outer_header_creation=ohc_data)

    def _parse_pdr_ie(self, pdr_data: Any, allocated_teid: int) -> PDR:
        pdr_id_ie = find_sub_ie(pdr_data, 56)
        if pdr_id_ie is None:
            raise MandatoryIeMissingError(IE_PDR_ID)
        pdr_id = pdr_id_ie["Val"].get_val()
        prec_ie = find_sub_ie(pdr_data, 29)
        prec = prec_ie["Val"].get_val() if prec_ie else 0
        pdi_data = find_sub_ie(pdr_data, 2)
        if pdi_data is None:
            raise MandatoryIeMissingError(IE_PDI)
        src_if_ie = find_sub_ie(pdi_data, 20)
        src_if = src_if_ie["If"].get_val() if src_if_ie else 0

        fteid_ie = find_sub_ie(pdi_data, 21)
        choose_fteid = bool(fteid_ie["CH"].get_val()) if fteid_ie else False
        local_teid = allocated_teid if choose_fteid else None
        local_ip = self.ip if choose_fteid else None
        if fteid_ie and not choose_fteid and fteid_ie["V4"].get_val():
            local_teid = fteid_ie["TEID"].get_val()
            local_ip = socket.inet_ntoa(fteid_ie["IPv4Addr"].to_bytes())

        net_inst_ie = find_sub_ie(pdi_data, 22)
        net_inst = None
        if net_inst_ie is not None:
            raw_val = net_inst_ie.get_val()
            if isinstance(raw_val, bytes):
                net_inst = ".".join(
                    part.decode("ascii", errors="replace")
                    for part in raw_val.split(b"\x08")
                    if part
                ) or raw_val.decode("ascii", errors="replace")

        ue_ip_ie = find_sub_ie(pdi_data, 93)
        ue_ip_str = None
        sd_val = 0
        if ue_ip_ie is not None:
            sd_val = ue_ip_ie["SD"].get_val()
            if ue_ip_ie["V4"].get_val():
                ue_ip_str = socket.inet_ntoa(ue_ip_ie["IPv4Addr"].to_bytes())

        pdi = PDI(
            source_interface=src_if,
            local_fteid_teid=local_teid,
            local_fteid_ip=local_ip,
            choose_fteid=choose_fteid,
            network_instance=net_inst,
            ue_ip=ue_ip_str,
            sd=sd_val,
        )
        ohr_ie = find_sub_ie(pdr_data, 95)
        ohr_val = ohr_ie["Desc"].get_val() if ohr_ie else None
        far_id_ie = find_sub_ie(pdr_data, 108)
        far_id_val = far_id_ie["Val"].get_val() if far_id_ie else 0
        qer_id_ie = find_sub_ie(pdr_data, 109)
        qer_id_val = qer_id_ie["Val"].get_val() if qer_id_ie else None
        return PDR(
            pdr_id=pdr_id,
            precedence=prec,
            pdi=pdi,
            outer_header_removal=ohr_val,
            far_id=far_id_val,
            qer_id=qer_id_val,
        )

    def _parse_far_ie(self, far_data: Any) -> FAR:
        far_id_ie = find_sub_ie(far_data, 108)
        if far_id_ie is None:
            raise MandatoryIeMissingError(IE_FAR_ID)
        far_id = far_id_ie["Val"].get_val()
        action_ie = find_sub_ie(far_data, 44)
        apply_action = self._parse_apply_action(action_ie) if action_ie else 0
        fp_ie = find_sub_ie(far_data, 4)
        fp = self._parse_forwarding_parameters(fp_ie) if fp_ie else None
        return FAR(far_id=far_id, apply_action=apply_action, forwarding_parameters=fp)

    @staticmethod
    def _parse_qer_ie(qer_data: Any) -> QER:
        qer_id_ie = find_sub_ie(qer_data, 109)
        if qer_id_ie is None:
            raise MandatoryIeMissingError(IE_QER_ID)
        qer_id = qer_id_ie["Val"].get_val()
        gate_ie = find_sub_ie(qer_data, 25)
        gate_status = (gate_ie["ULGate"].get_val(), gate_ie["DLGate"].get_val()) if gate_ie else (0, 0)
        mbr_ie = find_sub_ie(qer_data, 26)
        mbr = (mbr_ie["UL"].get_val(), mbr_ie["DL"].get_val()) if mbr_ie else None
        gbr_ie = find_sub_ie(qer_data, IE_GBR)
        gbr = (gbr_ie["UL"].get_val(), gbr_ie["DL"].get_val()) if gbr_ie else None
        qfi_ie = find_sub_ie(qer_data, 124)
        qfi_val = qfi_ie["QFI"].get_val() if qfi_ie else None
        return QER(qer_id=qer_id, gate_status=gate_status, mbr=mbr, gbr=gbr, qfi=qfi_val)

    def _handle_session_establishment_request(
        self,
        msg: Any,
        hdr: Dict[str, Any],
        addr: Tuple[str, int],
    ) -> None:
        """Handle PFCP Session Establishment Request."""
        seq_num = hdr["seq_num"]
        peer_ip = addr[0]
        peer_port = addr[1]
        cache_key = (peer_ip, peer_port, seq_num)

        now_ms = self.clock.now_ms() if self.clock else int(time.time() * 1000)
        self._purge_expired_cache(now_ms)

        # Retransmission check: if duplicate sequence number received, resend cached response
        if cache_key in self.retrans_cache:
            logger.info(
                "Resending cached Session Establishment Response to %s (seq=%d), no duplicate session created",
                addr,
                seq_num,
            )
            self._send(self.retrans_cache[cache_key][0], addr, "PFCP Session Establishment Response (Retransmission)")
            return

        ies = get_ies(msg)
        peer_node_id = None
        cp_seid: Optional[int] = None
        cp_ip: Optional[str] = None
        raw_pdr_list = []
        raw_far_list = []
        raw_qer_list = []

        for item in ies:
            itype = item["type"]
            data = item["data"]
            if itype == IE_NODE_ID:
                try:
                    peer_node_id = socket.inet_ntoa(data["Val"].to_bytes())
                except Exception:
                    pass
            elif itype == IE_FSEID:
                try:
                    cp_seid = data["SEID"].get_val()
                    if data["V4"].get_val():
                        cp_ip = socket.inet_ntoa(data["IPv4Addr"].to_bytes())
                except Exception:
                    pass
            elif itype == IE_CREATE_PDR:
                raw_pdr_list.append(data)
            elif itype == IE_CREATE_FAR:
                raw_far_list.append(data)
            elif itype == IE_CREATE_QER:
                raw_qer_list.append(data)

        # Source address validation: session message is only accepted from an associated peer IP.
        # Do not trust Node ID IE from an unassociated source address (TS 29.244 §6.2.6).
        if peer_ip not in self.associated_peers:
            sender_id = peer_ip
        else:
            sender_id = self.associated_peers[peer_ip]

        # Security pitfall: UPF only accepts session requests from associated Node IDs
        if sender_id not in self.associated_nodes and peer_ip not in self.associated_nodes:
            logger.warning("Rejecting Session Establishment: peer %s has no established PFCP association", sender_id)
            resp_bytes = encode_session_establishment_response(
                seq_num=seq_num,
                seid=cp_seid or 0,
                node_id=self.node_id,
                cause=CAUSE_NO_ESTABLISHED_PFCP_ASSOCIATION,
            )
            self._send(resp_bytes, addr, "PFCP Session Establishment Response (No Association)")
            return

        if cp_seid is None:
            logger.warning("Rejecting Session Establishment: missing CP F-SEID")
            resp_bytes = encode_session_establishment_response(
                seq_num=seq_num,
                seid=0,
                node_id=self.node_id,
                cause=CAUSE_MANDATORY_IE_MISSING,
                offending_ie=IE_FSEID,
            )
            self._send(resp_bytes, addr, "PFCP Session Establishment Response (Mandatory IE Missing)")
            return

        if len(raw_pdr_list) > MAX_PDRS_PER_SESSION:
            logger.warning("Rejecting Session Establishment: PDR count %d exceeds limit %d", len(raw_pdr_list), MAX_PDRS_PER_SESSION)
            resp_bytes = encode_session_establishment_response(
                seq_num=seq_num,
                seid=cp_seid,
                node_id=self.node_id,
                cause=CAUSE_RULE_CREATION_MODIFICATION_FAILURE,
                offending_ie=IE_CREATE_PDR,
            )
            self._send(resp_bytes, addr, "PFCP Session Establishment Response (Rule Creation Failure)")
            return

        # Allocate UP SEID and TEID using IdAllocator
        up_seid = self.up_seid_allocator.allocate()
        allocated_teid = self.teid_allocator.allocate()

        session = SessionContext(
            up_seid=up_seid,
            cp_seid=cp_seid,
            cp_node_id=sender_id,
            allocated_teid=allocated_teid,
        )

        try:
            for pdr_data in raw_pdr_list:
                session.add_pdr(self._parse_pdr_ie(pdr_data, allocated_teid))
            for far_data in raw_far_list:
                session.add_far(self._parse_far_ie(far_data))
            for qer_data in raw_qer_list:
                session.add_qer(self._parse_qer_ie(qer_data))

        except MandatoryIeMissingError as exc:
            self.up_seid_allocator.release(up_seid)
            self.teid_allocator.release(allocated_teid)
            logger.warning("Session Establishment failed (mandatory IE missing): %s", exc)
            resp_bytes = encode_session_establishment_response(
                seq_num=seq_num,
                seid=cp_seid or 0,
                node_id=self.node_id,
                cause=CAUSE_MANDATORY_IE_MISSING,
                offending_ie=exc.ie_type,
            )
            self._send(resp_bytes, addr, "PFCP Session Establishment Response (Mandatory IE Missing)")
            return
        except Exception as exc:
            self.up_seid_allocator.release(up_seid)
            self.teid_allocator.release(allocated_teid)
            logger.warning("Session Establishment failed: %s", exc)
            resp_bytes = encode_session_establishment_response(
                seq_num=seq_num,
                seid=cp_seid or 0,
                node_id=self.node_id,
                cause=CAUSE_RULE_CREATION_MODIFICATION_FAILURE,
                offending_ie=IE_CREATE_PDR,
            )
            self._send(resp_bytes, addr, "PFCP Session Establishment Response (Rule Creation Failure)")
            return

        # Store session
        self.sessions[up_seid] = session
        self.sessions_by_cp_seid[(sender_id, cp_seid)] = up_seid
        logger.info(
            "Created PFCP Session UP_SEID=0x%016x CP_SEID=0x%016x TEID=0x%08x (PDRs: %d, FARs: %d, QERs: %d)",
            up_seid,
            cp_seid,
            allocated_teid,
            len(session.pdrs),
            len(session.fars),
            len(session.qers),
        )

        # Build response
        created_pdrs = [{"pdr_id": 1, "fteid": (allocated_teid, self.ip)}]
        resp_bytes = encode_session_establishment_response(
            seq_num=seq_num,
            seid=cp_seid,
            node_id=self.node_id,
            cause=CAUSE_REQUEST_ACCEPTED,
            up_fseid=(up_seid, self.ip),
            created_pdrs=created_pdrs,
        )
        self.retrans_cache[cache_key] = (resp_bytes, now_ms + self.cache_timeout_ms)
        self._send(resp_bytes, addr, "PFCP Session Establishment Response")


    def send_session_report_request(self, seid: int, pdr_id: int = 2) -> None:
        """Send PFCP Session Report Request (Report Type: DLDR) to peer SMF (TS 29.244 §7.5.8)."""
        seq_num = self._next_seq_num
        self._next_seq_num = (self._next_seq_num + 1) & 0xFFFFFF
        from emu5g.pfcp.codec import encode_session_report_request
        report_bytes = encode_session_report_request(
            seid=seid,
            seq_num=seq_num,
            report_type_dldr=True,
            pdr_id=pdr_id,
        )
        target_addr = getattr(self, "last_peer_addr", ("127.0.0.4", 8805))
        self._send(report_bytes, target_addr, "PFCP Session Report Request")
