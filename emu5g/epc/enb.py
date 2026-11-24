"""4G LTE eNodeB (eNB) Network Function Entity (TS 36.300 / TS 36.413 / TS 36.423 / TS 36.331).

Task T7.1, T7.2a & T7.2b:
- Binds to IP loopback 127.0.0.20.
- Interfaces:
  - S1-MME: TCP 36412 (S1AP towards MME, length-prefixed framing)
  - S1-U: UDP 2152 (GTPv1-U towards SGW)
  - X2: TCP 36422 (X2AP towards peer eNB)
  - Uu: TCP 36401 (Uu radio link towards Air simulation)
- Broadcasts MIB, SIB1..3, SIB6, SIB7.
- Handles RRC Connection Request (Msg3) -> RRC Connection Setup (Msg4) -> RRC Connection Setup Complete (Msg5).
- Handles LTE RRC AS SecurityModeCommand -> UECapabilityEnquiry -> RRCConnectionReconfiguration (DRB1 + NAS)
  -> RRCConnectionReconfigurationComplete -> S1AP InitialContextSetupResponse.
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

from emu5g.common.framing import async_read_frame, send_frame
from emu5g.gtpu.codec import decode_gtpu
from emu5g.epc.rrc import (
    build_mib,
    build_rrc_connection_reconfiguration_attach,
    build_rrc_connection_release,
    build_rrc_connection_setup,
    build_rrc_paging,
    build_rrc_security_mode_command,
    build_sib1,
    build_system_information,
    build_ue_capability_enquiry,
    decode_rrc_connection_request,
    decode_rrc_connection_setup_complete,
    decode_rrc_paging,
    decode_rrc_ul_dcch,
)
from emu5g.epc.s1ap import (
    PROC_INITIAL_CONTEXT_SETUP,
    PROC_PAGING,
    PROC_UE_CONTEXT_RELEASE,
    build_initial_context_setup_response,
    build_initial_ue_message,
    build_ue_context_release_complete,
    build_ue_context_release_request,
    build_uplink_nas_transport,
    decode_s1ap_pdu,
    plmn_to_bytes,
)

logger = logging.getLogger(__name__)


class _EnbUdpProtocol(asyncio.DatagramProtocol):
    def __init__(self, node: "EnbNode") -> None:
        self.node = node

    def datagram_received(self, data: bytes, addr: Tuple[str, int]) -> None:
        self.node.on_udp_datagram(data, addr)


class EnbNode:
    """4G E-UTRAN Node B (eNB) entity."""

    DEFAULT_IP = "127.0.0.20"

    def __init__(
        self,
        ip: str = DEFAULT_IP,
        s1ap_port: int = 36412,
        s1u_port: int = 2152,
        x2ap_port: int = 36422,
        uu_port: int = 36401,
        enb_id: int = 1,
        mcc: str = "001",
        mnc: str = "01",
        tac: int = 1,
        cell_id: int = 1,
        q_rxlevmin: int = -128,
        mme_ip: str = "127.0.0.21",
        mme_s1ap_port: int = 36412,
        trace_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
        local_clock: Optional[Any] = None,
        inactivity_timeout_s: Optional[float] = None,
    ) -> None:
        self.ip = ip
        self.s1ap_port = s1ap_port
        self.s1u_port = s1u_port
        self.x2ap_port = x2ap_port
        self.uu_port = uu_port
        self.enb_id = enb_id
        self.mcc = mcc
        self.mnc = mnc
        self.tac = tac
        self.cell_id = cell_id
        self.q_rxlevmin = q_rxlevmin
        self.mme_ip = mme_ip
        self.mme_s1ap_port = mme_s1ap_port
        self.trace_callback = trace_callback
        self.local_clock = local_clock
        self.inactivity_timeout_s = inactivity_timeout_s
        self._inactivity_timers: Dict[int, Any] = {}
        self._stopped: bool = False

        self.plmn_id_bytes = plmn_to_bytes(mcc, mnc)

        self._s1ap_server: Optional[asyncio.Server] = None
        self._x2ap_server: Optional[asyncio.Server] = None
        self._uu_server: Optional[asyncio.Server] = None
        self._s1u_transport: Optional[asyncio.DatagramTransport] = None
        self.is_running: bool = False
        self.active_connections: List[asyncio.StreamWriter] = []
        self._client_tasks: set[asyncio.Task] = set()

        self._next_enb_ue_id = 1
        self.ue_contexts: Dict[int, Dict[str, Any]] = {}

        self.air_client: Optional[Any] = None
        self._mme_reader: Optional[asyncio.StreamReader] = None
        self._mme_writer: Optional[asyncio.StreamWriter] = None
        self._mme_recv_task: Optional[asyncio.Task] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._enb_to_ue_id: Dict[int, str] = {}
        self._ue_to_enb_id: Dict[str, int] = {}
        self._ue_to_mme_id: Dict[str, int] = {}

    def _emit_rrc_trace(self, channel: str, src: str, dst: str, name: str, raw: bytes) -> None:
        if not self.trace_callback:
            return
        ts = self.local_clock.now_ms() if self.local_clock else int(time.time() * 1000)
        self.trace_callback({
            "proto": "lte-rrc",
            "channel": channel,
            "src": src,
            "dst": dst,
            "raw_hex": raw.hex(),
            "ts_sim_ms": ts,
            "name": name,
        })

    def get_mib(self, sfn: int = 16) -> bytes:
        """Generate broadcast MIB."""
        return build_mib(dl_bandwidth="n50", sfn=sfn)

    def get_sib1(self) -> bytes:
        """Generate broadcast SIB1."""
        return build_sib1(
            plmn=f"{self.mcc}{self.mnc}",
            tac=self.tac,
            cell_id=self.cell_id,
            q_rxlevmin=self.q_rxlevmin,
        )

    def get_system_information(self) -> bytes:
        """Generate broadcast SystemInformation (SIB2, SIB3, SIB6, SIB7)."""
        return build_system_information(q_rxlevmin=self.q_rxlevmin)

    def broadcast_sib1(self) -> bytes:
        """Broadcast LTE SIB1 (carrying PLMN + TAC + Cell ID) over AirProcess."""
        sib1_raw = self.get_sib1()
        self._emit_rrc_trace(
            "lte-rrc.bcch.dl.sch",
            f"enb{self.enb_id}",
            "Broadcast",
            "SystemInformationBlockType1",
            sib1_raw,
        )
        if self.air_client:
            self.air_client.send({
                "msg_type": "BROADCAST",
                "pci": self.cell_id,
                "sib1_hex": sib1_raw.hex(),
            })
        return sib1_raw

    def process_rrc_connection_request(self, raw_msg3: bytes) -> bytes:
        """Process RRCConnectionRequest (Msg3) and return RRCConnectionSetup (Msg4)."""
        req_info = decode_rrc_connection_request(raw_msg3)
        ue_id = req_info.get("ue_identity")
        cause = req_info.get("establishment_cause", "mo-Signalling")
        enb_ue_id = self._next_enb_ue_id
        self._next_enb_ue_id += 1

        self.ue_contexts[enb_ue_id] = {
            "enb_ue_s1ap_id": enb_ue_id,
            "random_ue_id": ue_id,
            "establishment_cause": cause,
            "state": "RRC_SETUP_SENT",
        }
        return build_rrc_connection_setup(rrc_transaction_identifier=1)

    def process_rrc_connection_setup_complete(
        self,
        raw_msg5: bytes,
        enb_ue_s1ap_id: int = 1,
    ) -> Tuple[int, bytes]:
        """Process RRCConnectionSetupComplete (Msg5) and return S1AP InitialUEMessage for MME."""
        cmp_info = decode_rrc_connection_setup_complete(raw_msg5)
        nas_pdu = cmp_info.get("dedicated_info_nas", b"")

        if enb_ue_s1ap_id in self.ue_contexts:
            self.ue_contexts[enb_ue_s1ap_id]["state"] = "RRC_CONNECTED"

        s1ap_pdu = build_initial_ue_message(
            enb_ue_s1ap_id=enb_ue_s1ap_id,
            nas_pdu=nas_pdu,
            plmn_id=self.plmn_id_bytes,
            tac=self.tac,
            cell_id=self.cell_id,
            rrc_cause="mo-Signalling",
        )
        return enb_ue_s1ap_id, s1ap_pdu

    def forward_ul_nas(
        self,
        enb_ue_s1ap_id: int,
        mme_ue_s1ap_id: int,
        nas_pdu: bytes,
    ) -> bytes:
        """Wrap uplink NAS PDU into S1AP UplinkNASTransport."""
        return build_uplink_nas_transport(
            enb_ue_s1ap_id=enb_ue_s1ap_id,
            mme_ue_s1ap_id=mme_ue_s1ap_id,
            nas_pdu=nas_pdu,
            plmn_id=self.plmn_id_bytes,
            tac=self.tac,
            cell_id=self.cell_id,
        )

    def _cancel_inactivity_timer(self, enb_ue_id: int) -> None:
        handle = self._inactivity_timers.pop(enb_ue_id, None)
        if handle is not None and self.local_clock is not None and hasattr(self.local_clock, "cancel"):
            try:
                self.local_clock.cancel(handle)
            except Exception:
                pass

    def _reset_inactivity_timer(self, enb_ue_id: int) -> None:
        self._cancel_inactivity_timer(enb_ue_id)
        if (
            self._stopped
            or not self.is_running
            or self.inactivity_timeout_s is None
            or self.inactivity_timeout_s <= 0
            or self.local_clock is None
        ):
            return

        delay_ms = max(1, int(round(self.inactivity_timeout_s * 1000)))

        def _on_timeout() -> None:
            self._inactivity_timers.pop(enb_ue_id, None)
            if self._stopped or not self.is_running:
                return
            ctx = self.ue_contexts.get(enb_ue_id)
            if not ctx or not ctx.get("drb_active") or ctx.get("release_requested"):
                return
            ctx["release_requested"] = True
            ue_id = ctx.get("ue_id") or self._enb_to_ue_id.get(enb_ue_id)
            mme_ue_id = ctx.get("mme_ue_s1ap_id") or (self._ue_to_mme_id.get(ue_id, enb_ue_id) if ue_id else enb_ue_id)
            rel_req = self.handle_ue_inactivity(mme_ue_id, enb_ue_id)
            self._send_to_mme(rel_req)

        self._inactivity_timers[enb_ue_id] = self.local_clock.call_later(delay_ms, _on_timeout)

    def on_udp_datagram(self, data: bytes, addr: Tuple[str, int]) -> None:
        try:
            gtp = decode_gtpu(data)
        except Exception as e:
            logger.debug(f"eNB#{self.enb_id}: Failed to decode GTP-U datagram: {e}")
            return
        teid = gtp["teid"]
        payload = gtp["payload"]
        for enb_ue_id, ctx in list(self.ue_contexts.items()):
            if ctx.get("enb_s1u_teid") == teid:
                ue_id = ctx.get("ue_id") or self._enb_to_ue_id.get(enb_ue_id)
                if ue_id and self.air_client:
                    self._reset_inactivity_timer(enb_ue_id)
                    self.air_client.send({
                        "msg_type": "DL_DRB_MESSAGE",
                        "ue_id": ue_id,
                        "pci": self.cell_id,
                        "drb_id": 1,
                        "pdu": payload.hex(),
                    })
                break

    async def start(self) -> None:
        """Start listening on eNB interfaces."""
        if self.is_running:
            return

        loop = asyncio.get_running_loop()
        self._loop = loop

        self._s1ap_server = await asyncio.start_server(
            self._handle_s1ap_conn, host=self.ip, port=self.s1ap_port
        )
        if self.s1ap_port == 0 and self._s1ap_server.sockets:
            self.s1ap_port = self._s1ap_server.sockets[0].getsockname()[1]

        self._x2ap_server = await asyncio.start_server(
            self._handle_x2ap_conn, host=self.ip, port=self.x2ap_port
        )
        if self.x2ap_port == 0 and self._x2ap_server.sockets:
            self.x2ap_port = self._x2ap_server.sockets[0].getsockname()[1]

        self._uu_server = await asyncio.start_server(
            self._handle_uu_conn, host=self.ip, port=self.uu_port
        )
        if self.uu_port == 0 and self._uu_server.sockets:
            self.uu_port = self._uu_server.sockets[0].getsockname()[1]

        t, _ = await loop.create_datagram_endpoint(
            lambda: _EnbUdpProtocol(self),
            local_addr=(self.ip, self.s1u_port),
        )
        self._s1u_transport = t
        if self.s1u_port == 0:
            self.s1u_port = t.get_extra_info("sockname")[1]

        self.is_running = True
        logger.info(f"eNB#{self.enb_id} started on {self.ip}")

    async def stop(self) -> None:
        """Gracefully stop eNB servers."""
        self._stopped = True
        self.is_running = False
        for uid in list(self._inactivity_timers.keys()):
            self._cancel_inactivity_timer(uid)

        for t in list(self._client_tasks):
            if not t.done():
                t.cancel()
        if self._client_tasks:
            await asyncio.gather(*self._client_tasks, return_exceptions=True)
            self._client_tasks.clear()

        if self._mme_recv_task:
            self._mme_recv_task.cancel()
            try:
                await self._mme_recv_task
            except Exception:
                pass
            self._mme_recv_task = None

        if self._mme_writer:
            try:
                self._mme_writer.close()
                await asyncio.wait_for(self._mme_writer.wait_closed(), timeout=0.2)
            except Exception:
                pass
            self._mme_writer = None
            self._mme_reader = None

        if self.air_client:
            self.air_client.close()
            self.air_client = None

        for w in list(self.active_connections):
            try:
                w.close()
                await asyncio.wait_for(w.wait_closed(), timeout=0.2)
            except asyncio.TimeoutError:
                logger.warning(f"eNB#{self.enb_id}: active connection wait_closed timed out")
            except Exception as e:
                logger.warning(f"eNB#{self.enb_id}: active connection close error: {e}")
        self.active_connections.clear()

        for srv in (self._s1ap_server, self._x2ap_server, self._uu_server):
            if srv:
                srv.close()
                try:
                    await asyncio.wait_for(srv.wait_closed(), timeout=0.5)
                except asyncio.TimeoutError:
                    logger.warning(f"eNB#{self.enb_id}: server wait_closed timed out")
                except Exception as e:
                    logger.warning(f"eNB#{self.enb_id}: server wait_closed error: {e}")
        self._s1ap_server = None
        self._x2ap_server = None
        self._uu_server = None

        if self._s1u_transport:
            self._s1u_transport.close()
            self._s1u_transport = None
        await asyncio.sleep(0.05)

        logger.info(f"eNB#{self.enb_id} stopped")

    def setup_air(self, air_port: int, local_clock: Optional[Any] = None) -> None:
        """Connect to AirProcess simulation medium as eNB."""
        from emu5g.radio.air import AirClient
        clock = local_clock or self.local_clock
        self.air_client = AirClient(
            entity_id=f"enb{self.enb_id}",
            entity_type="enb",
            air_port=air_port,
            pci=self.cell_id,
            local_clock=clock,
        )
        self.air_client.on_message_callback = self._handle_air_message
        self.air_client.connect()

    async def connect_mme(self) -> None:
        """Connect to MME over S1AP TCP client connection."""
        self._loop = asyncio.get_running_loop()
        self._mme_reader, self._mme_writer = await asyncio.open_connection(
            self.mme_ip, self.mme_s1ap_port
        )
        self._mme_recv_task = asyncio.create_task(self._mme_recv_loop())

    def _send_to_mme(self, data: bytes) -> None:
        if self._loop and self._loop.is_running():
            self._loop.call_soon_threadsafe(self._do_write_mme, data)
        elif self._mme_writer:
            send_frame(self._mme_writer, data)

    def _do_write_mme(self, data: bytes) -> None:
        if self.is_running and self._mme_writer and not self._mme_writer.is_closing():
            send_frame(self._mme_writer, data)

    def _send_rrc_dl_dcch(self, ue_id: str, raw: bytes, name: str) -> None:
        self._emit_rrc_trace("lte-rrc.dl.dcch", f"enb{self.enb_id}", ue_id, name, raw)
        if self.air_client:
            self.air_client.send({
                "msg_type": "DL_DCCH_MESSAGE",
                "rrc_type": "LTE_RRC_DL_DCCH",
                "ue_id": ue_id,
                "pci": self.cell_id,
                "sdu_hex": raw.hex(),
            })

    def _handle_air_message(self, msg: Dict[str, Any]) -> None:
        msg_type = msg.get("msg_type")
        ue_id = msg.get("ue_id")
        slot = msg.get("slot", 0)

        if msg_type == "PRACH_MSG1":
            preamble = msg.get("preamble_index", 0)
            rar = {
                "msg_type": "RAR_MSG2",
                "pci": self.cell_id,
                "slot": slot,
                "rapid": preamble,
                "tc_rnti": 10,
            }
            if self.air_client:
                self.air_client.send(rar)

        elif msg_type == "MSG3_RRC_SETUP_REQ":
            sdu_hex = msg.get("sdu_hex", "")
            raw_msg3 = bytes.fromhex(sdu_hex) if sdu_hex else b""
            msg4_raw = self.process_rrc_connection_request(raw_msg3)
            enb_ue_id = self._next_enb_ue_id - 1
            if ue_id:
                self._enb_to_ue_id[enb_ue_id] = ue_id
                self._ue_to_enb_id[ue_id] = enb_ue_id
                self.ue_contexts[enb_ue_id]["ue_id"] = ue_id

            msg4 = {
                "msg_type": "MSG4_RRC_SETUP",
                "pci": self.cell_id,
                "tc_rnti": 10,
                "sdu_hex": msg4_raw.hex(),
                "ue_id": ue_id,
            }
            if self.air_client:
                self.air_client.send(msg4)

        elif msg_type == "UL_DCCH_MESSAGE":
            sdu_hex = msg.get("sdu_hex", "")
            if not sdu_hex:
                return
            sdu_bytes = bytes.fromhex(sdu_hex)
            enb_ue_id = self._ue_to_enb_id.get(ue_id, 1)
            ctx = self.ue_contexts.get(enb_ue_id, {})

            # Check if this is an LTE RRC UL-DCCH PDU (SecurityModeComplete, UECapabilityInformation,
            # RRCConnectionReconfigurationComplete, ULInformationTransfer)
            if msg.get("rrc_type") == "LTE_RRC_UL_DCCH":
                try:
                    ul_info = decode_rrc_ul_dcch(sdu_bytes)
                except Exception as e:
                    logger.warning(f"eNB#{self.enb_id}: Failed to decode LTE RRC UL-DCCH: {e}")
                    return

                rrc_mtype = ul_info.get("msg_type")
                if rrc_mtype == "securityModeComplete":
                    ctx["as_security_active"] = True
                    cap_enq = build_ue_capability_enquiry(rrc_transaction_identifier=0)
                    if ue_id:
                        self._send_rrc_dl_dcch(ue_id, cap_enq, "UECapabilityEnquiry")
                    return

                elif rrc_mtype == "ueCapabilityInformation":
                    ctx["ue_capability_received"] = True
                    recfg = build_rrc_connection_reconfiguration_attach(
                        rrc_transaction_identifier=1,
                        drb_id=1,
                        eps_bearer_id=ctx.get("erab_id", 5),
                        nas_pdu=ctx.get("pending_attach_accept_nas"),
                    )
                    if ue_id:
                        self._send_rrc_dl_dcch(ue_id, recfg, "RRCConnectionReconfiguration")
                    return

                elif rrc_mtype == "rrcConnectionReconfigurationComplete":
                    ctx["drb_active"] = True
                    ctx["release_requested"] = False
                    enb_teid = 2000 + enb_ue_id
                    ctx["enb_s1u_teid"] = enb_teid
                    mme_ue_id = ctx.get("mme_ue_s1ap_id") or self._ue_to_mme_id.get(ue_id, enb_ue_id)
                    init_ctxt_resp = build_initial_context_setup_response(
                        mme_ue_s1ap_id=mme_ue_id,
                        enb_ue_s1ap_id=enb_ue_id,
                        erab_id=ctx.get("erab_id", 5),
                        enb_ip=self.ip,
                        enb_teid=enb_teid,
                    )
                    self._send_to_mme(init_ctxt_resp)
                    self._reset_inactivity_timer(enb_ue_id)
                    return

                elif rrc_mtype == "ulInformationTransfer":
                    inner_nas = ul_info.get("nas_pdu", b"")
                    if inner_nas:
                        mme_ue_id = self._ue_to_mme_id.get(ue_id, enb_ue_id)
                        s1ap_pdu = self.forward_ul_nas(
                            enb_ue_s1ap_id=enb_ue_id,
                            mme_ue_s1ap_id=mme_ue_id,
                            nas_pdu=inner_nas,
                        )
                        self._send_to_mme(s1ap_pdu)
                        if ctx.get("drb_active"):
                            self._reset_inactivity_timer(enb_ue_id)
                    return

            # Check if this is Msg5 (RRCConnectionSetupComplete)
            if ctx.get("state") == "RRC_SETUP_SENT":
                try:
                    _, s1ap_pdu = self.process_rrc_connection_setup_complete(sdu_bytes, enb_ue_s1ap_id=enb_ue_id)
                    self._send_to_mme(s1ap_pdu)
                    return
                except Exception as e:
                    logger.debug(f"Msg5 decode failed: {e}")

            # Otherwise, forward NAS over S1AP UplinkNASTransport
            mme_ue_id = self._ue_to_mme_id.get(ue_id, enb_ue_id)
            s1ap_pdu = self.forward_ul_nas(
                enb_ue_s1ap_id=enb_ue_id,
                mme_ue_s1ap_id=mme_ue_id,
                nas_pdu=sdu_bytes,
            )
            self._send_to_mme(s1ap_pdu)

    async def _mme_recv_loop(self) -> None:
        try:
            while self.is_running and self._mme_reader:
                data = await async_read_frame(self._mme_reader)
                if not data:
                    break
                pdu_info = decode_s1ap_pdu(data)
                enb_ue_id = pdu_info.get("enb_ue_s1ap_id", 1)
                mme_ue_id = pdu_info.get("mme_ue_s1ap_id")
                ue_id = self._enb_to_ue_id.get(enb_ue_id)
                if ue_id and mme_ue_id is not None:
                    self._ue_to_mme_id[ue_id] = mme_ue_id

                nas_pdu = pdu_info.get("nas_pdu")
                proc_code = pdu_info.get("procedure_code")

                if proc_code == PROC_INITIAL_CONTEXT_SETUP and mme_ue_id is not None:
                    ctx = self.ue_contexts.setdefault(enb_ue_id, {"enb_ue_s1ap_id": enb_ue_id})
                    ctx["mme_ue_s1ap_id"] = mme_ue_id
                    ctx["sgw_ip"] = pdu_info.get("sgw_ip")
                    ctx["sgw_teid"] = pdu_info.get("sgw_teid")
                    ctx["k_enb"] = pdu_info.get("k_enb")
                    ctx["erab_id"] = pdu_info.get("erab_id", 5)
                    ctx["pending_attach_accept_nas"] = nas_pdu

                    if ue_id and self.air_client:
                        if nas_pdu is None:
                            # Service Request reactivation: re-establish DRB1 directly
                            recfg = build_rrc_connection_reconfiguration_attach(
                                rrc_transaction_identifier=1,
                                drb_id=1,
                                eps_bearer_id=ctx["erab_id"],
                                nas_pdu=None,
                            )
                            self._send_rrc_dl_dcch(ue_id, recfg, "RRCConnectionReconfiguration")
                        else:
                            # Initial Attach: LTE RRC AS SecurityModeCommand -> UECapabilityEnquiry -> RRCConnectionReconfiguration
                            rrc_smc = build_rrc_security_mode_command(
                                rrc_transaction_identifier=0,
                                ciphering_alg="eea2",
                                integrity_alg="eia2",
                            )
                            self._send_rrc_dl_dcch(ue_id, rrc_smc, "SecurityModeCommand")
                    continue

                if proc_code == PROC_UE_CONTEXT_RELEASE:
                    self._cancel_inactivity_timer(enb_ue_id)
                    rrc_rel, s1ap_cmp = self.handle_ue_context_release_command(data)
                    if ue_id and self.air_client:
                        self._send_rrc_dl_dcch(ue_id, rrc_rel, "RRCConnectionRelease")
                    self._send_to_mme(s1ap_cmp)
                    ctx = self.ue_contexts.pop(enb_ue_id, None)
                    if ctx:
                        ctx["drb_active"] = False
                        ctx["state"] = "RRC_IDLE"
                    continue

                if proc_code == PROC_PAGING:
                    rrc_paging = self.handle_s1ap_paging(data)
                    self._emit_rrc_trace("lte-rrc.pcch", f"enb{self.enb_id}", "Broadcast", "Paging", rrc_paging)
                    if self.air_client:
                        self.air_client.send({
                            "msg_type": "PCCH_PAGING",
                            "pci": self.cell_id,
                            "sdu_hex": rrc_paging.hex(),
                        })
                    continue

                if nas_pdu and self.air_client and ue_id:
                    dl_dcch = {
                        "msg_type": "DL_DCCH_MESSAGE",
                        "ue_id": ue_id,
                        "pci": self.cell_id,
                        "sdu_hex": nas_pdu.hex(),
                    }
                    self.air_client.send(dl_dcch)
        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.debug(f"eNB MME recv loop error: {e}")

    def handle_ue_inactivity(self, mme_ue_s1ap_id: int, enb_ue_s1ap_id: int) -> bytes:
        """Trigger S1AP UEContextReleaseRequest towards MME due to user inactivity."""
        return build_ue_context_release_request(
            mme_ue_s1ap_id=mme_ue_s1ap_id,
            enb_ue_s1ap_id=enb_ue_s1ap_id,
            cause_group="radioNetwork",
            cause_value="user-inactivity",
        )

    def handle_ue_context_release_command(self, cmd_raw: bytes) -> Tuple[bytes, bytes]:
        """Process S1AP UEContextReleaseCommand.

        Returns (rrc_connection_release, s1ap_ue_context_release_complete).
        """
        dec = decode_s1ap_pdu(cmd_raw)
        mme_ue_id = dec.get("mme_ue_s1ap_id", 1)
        enb_ue_id = dec.get("enb_ue_s1ap_id", 1)

        rrc_rel = build_rrc_connection_release(rrc_transaction_identifier=0, release_cause="other")
        s1ap_cmp = build_ue_context_release_complete(mme_ue_s1ap_id=mme_ue_id, enb_ue_s1ap_id=enb_ue_id)
        return rrc_rel, s1ap_cmp

    def handle_s1ap_paging(self, paging_raw: bytes) -> bytes:
        """Process S1AP Paging and broadcast/transmit LTE RRC Paging on PCCH."""
        dec = decode_s1ap_pdu(paging_raw)
        mmec = dec.get("mmec", 1)
        m_tmsi = dec.get("m_tmsi", 1)
        return build_rrc_paging(mmec=mmec, m_tmsi=m_tmsi, cn_domain="ps")

    async def _handle_s1ap_conn(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        cur_task = asyncio.current_task()
        if cur_task:
            self._client_tasks.add(cur_task)
        self.active_connections.append(writer)
        try:
            while self.is_running:
                data = await reader.read(4096)
                if not data:
                    break
        except Exception:
            pass
        finally:
            if cur_task:
                self._client_tasks.discard(cur_task)
            try:
                writer.close()
                await asyncio.wait_for(writer.wait_closed(), timeout=0.2)
            except Exception:
                pass
            if writer in self.active_connections:
                self.active_connections.remove(writer)

    async def _handle_x2ap_conn(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        cur_task = asyncio.current_task()
        if cur_task:
            self._client_tasks.add(cur_task)
        self.active_connections.append(writer)
        try:
            while self.is_running:
                data = await reader.read(4096)
                if not data:
                    break
        except Exception:
            pass
        finally:
            if cur_task:
                self._client_tasks.discard(cur_task)
            try:
                writer.close()
                await asyncio.wait_for(writer.wait_closed(), timeout=0.2)
            except Exception:
                pass
            if writer in self.active_connections:
                self.active_connections.remove(writer)

    async def _handle_uu_conn(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        cur_task = asyncio.current_task()
        if cur_task:
            self._client_tasks.add(cur_task)
        self.active_connections.append(writer)
        try:
            while self.is_running:
                data = await reader.read(4096)
                if not data:
                    break
        except Exception:
            pass
        finally:
            if cur_task:
                self._client_tasks.discard(cur_task)
            try:
                writer.close()
                await asyncio.wait_for(writer.wait_closed(), timeout=0.2)
            except Exception:
                pass
            if writer in self.active_connections:
                self.active_connections.remove(writer)
