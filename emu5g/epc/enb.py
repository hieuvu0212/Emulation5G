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
from emu5g.crypto.kdf import derive_s_kgnb
from emu5g.gtpu.codec import decode_gtpu, encode_gtpu
from emu5g.rrc.nr_rrc_dcch import build_cg_config_info, decode_cg_config
from emu5g.epc.rrc import (
    build_measurement_report,
    build_mib,
    build_rrc_connection_reconfiguration_attach,
    build_rrc_connection_reconfiguration_b1_nr,
    build_rrc_connection_reconfiguration_dedicated_bearer,
    build_rrc_connection_reconfiguration_endc,
    build_rrc_connection_reconfiguration_meas_config,
    build_rrc_connection_reconfiguration_mobility,
    build_rrc_connection_reconfiguration_release_bearer,
    build_rrc_connection_release,
    build_rrc_connection_setup,
    build_rrc_paging,
    build_rrc_security_mode_command,
    build_sib1,
    build_system_information,
    build_ue_capability_enquiry,
    decode_measurement_report,
    decode_rrc_connection_request,
    decode_rrc_connection_setup_complete,
    decode_rrc_paging,
    decode_rrc_ul_dcch,
)
from emu5g.epc.s1ap import (
    build_e_rab_modification_indication,
    PROC_ENB_STATUS_TRANSFER as S1_PROC_ENB_STATUS_TRANSFER,
    PROC_HANDOVER_NOTIFICATION as S1_PROC_HANDOVER_NOTIF,
    PROC_HANDOVER_PREPARATION as S1_PROC_HANDOVER_PREP,
    PROC_HANDOVER_RESOURCE_ALLOCATION as S1_PROC_HANDOVER_RES_ALLOC,
    PROC_E_RAB_RELEASE,
    PROC_E_RAB_SETUP,
    PROC_INITIAL_CONTEXT_SETUP,
    build_e_rab_release_response,
    build_e_rab_setup_response,
    PROC_MME_STATUS_TRANSFER as S1_PROC_MME_STATUS_TRANSFER,
    PROC_PAGING,
    PROC_PATH_SWITCH_REQUEST,
    PROC_UE_CONTEXT_RELEASE,
    build_enb_status_transfer,
    build_handover_command,
    build_handover_notify,
    build_handover_request,
    build_handover_request_ack,
    build_handover_required,
    build_initial_context_setup_response,
    build_initial_ue_message,
    build_mme_status_transfer,
    build_path_switch_request,
    build_target_to_source_container,
    build_ue_context_release_complete,
    build_ue_context_release_request,
    build_uplink_nas_transport,
    decode_s1ap_pdu,
    plmn_to_bytes,
)
from emu5g.epc.x2ap import (
    build_x2ap_sgnb_addition_request,
    build_x2ap_sgnb_addition_request_ack,
    build_x2ap_sgnb_reconfiguration_complete,
    PROC_HANDOVER_PREPARATION as X2_PROC_HANDOVER_PREP,
    PROC_SN_STATUS_TRANSFER as X2_PROC_SN_STATUS_TRANSFER,
    PROC_UE_CONTEXT_RELEASE as X2_PROC_UE_CONTEXT_RELEASE,
    build_x2ap_handover_request,
    build_x2ap_handover_request_ack,
    build_x2ap_sn_status_transfer,
    build_x2ap_ue_context_release,
    decode_x2ap_pdu,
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
        sgw_s1u_port: int = 2152,
        trace_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
        local_clock: Optional[Any] = None,
        inactivity_timeout_s: Optional[float] = None,
        handover_mode: str = "x2",
        auto_meas_config: bool = False,
        enable_endc: bool = False,
        endc_sgnb_pci: int = 10,
        b1_threshold_rsrp: int = 70,
        auto_broadcast: bool = False,
        broadcast_interval_ms: int = 20,
        position: Optional[Tuple[float, float]] = None,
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
        self.sgw_s1u_port = sgw_s1u_port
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
        self._x2_peers: Dict[int, Dict[str, Any]] = {}
        self._x2_writers: List[asyncio.StreamWriter] = []
        self._x2_ue_map: Dict[int, int] = {}
        self.handover_mode = handover_mode
        self.prefer_s1_handover: bool = (handover_mode == "s1")
        self.auto_meas_config: bool = auto_meas_config
        self.enable_endc: bool = enable_endc
        self.endc_sgnb_pci: int = endc_sgnb_pci
        self.b1_threshold_rsrp: int = b1_threshold_rsrp
        self.auto_broadcast: bool = auto_broadcast
        self.broadcast_interval_ms: int = broadcast_interval_ms
        self.position: Optional[Tuple[float, float]] = position
        self._broadcast_timer: Optional[Any] = None
        self.handover_completed: bool = False
        self.endc_established: bool = False

    def _resolve_x2_peer_ip(self, label: str, writer: Optional[asyncio.StreamWriter] = None) -> str:
        if writer is not None:
            try:
                peer = writer.get_extra_info("peername")
                if peer and isinstance(peer, tuple) and peer[0]:
                    return str(peer[0])
            except Exception:
                pass
        for pci, pinfo in self._x2_peers.items():
            if f"enb{pci}" == label or f"sgnb{pci}" == label:
                if pinfo.get("ip"):
                    return str(pinfo["ip"])
                w = pinfo.get("writer")
                if w is not None:
                    try:
                        peer = w.get_extra_info("peername")
                        if peer and isinstance(peer, tuple) and peer[0]:
                            return str(peer[0])
                    except Exception:
                        pass
        for pinfo in self._x2_peers.values():
            if pinfo.get("ip"):
                return str(pinfo["ip"])
        return self.ip

    def _emit_x2ap_trace(
        self,
        src: str,
        dst: str,
        name: str,
        raw: bytes,
        is_rx: bool = False,
        writer: Optional[asyncio.StreamWriter] = None,
        peer_ip: Optional[str] = None,
    ) -> None:
        if not self.trace_callback:
            return
        ts = self.local_clock.now_ms() if self.local_clock else int(time.time() * 1000)
        resolved_peer = peer_ip or self._resolve_x2_peer_ip(src if is_rx else dst, writer=writer)
        src_ip = resolved_peer if is_rx else self.ip
        dst_ip = self.ip if is_rx else resolved_peer
        self.trace_callback({
            "proto": "x2ap",
            "src": src,
            "dst": dst,
            "raw_hex": raw.hex(),
            "ts_sim_ms": ts,
            "name": name,
            "l4": {"src": f"{src_ip}:36422", "dst": f"{dst_ip}:36422", "ppid": 27},
        })

    def _emit_s1ap_trace(self, dst: str, name: str, raw: bytes, is_rx: bool = False) -> None:
        if not self.trace_callback:
            return
        ts = self.local_clock.now_ms() if self.local_clock else int(time.time() * 1000)
        mme_peer_ip = self.mme_ip
        if self._mme_writer is not None:
            try:
                peer = self._mme_writer.get_extra_info("peername")
                if peer and isinstance(peer, tuple) and peer[0]:
                    mme_peer_ip = str(peer[0])
            except Exception:
                pass
        src_ip = mme_peer_ip if is_rx else self.ip
        dst_ip = self.ip if is_rx else mme_peer_ip
        self.trace_callback({
            "proto": "s1ap",
            "src": dst if is_rx else f"enb{self.enb_id}",
            "dst": f"enb{self.enb_id}" if is_rx else dst,
            "raw_hex": raw.hex(),
            "ts_sim_ms": ts,
            "name": name,
            "l4": {"src": f"{src_ip}:36412", "dst": f"{dst_ip}:36412", "ppid": 18},
        })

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
        if self._broadcast_timer is not None and self.local_clock and hasattr(self.local_clock, "cancel"):
            try:
                self.local_clock.cancel(self._broadcast_timer)
            except Exception:
                pass
            self._broadcast_timer = None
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
            position=self.position,
            local_clock=clock,
        )
        self.air_client.on_message_callback = self._handle_air_message
        self.air_client.connect()
        if self.auto_broadcast:
            self._schedule_broadcast(clock)

    def _schedule_broadcast(self, clock: Optional[Any]) -> None:
        if not clock or not hasattr(clock, "call_later") or self._stopped:
            return
        def _tick() -> None:
            if self._stopped or not self.air_client:
                return
            self.broadcast_sib1()
            self._schedule_broadcast(clock)
        self._broadcast_timer = clock.call_later(self.broadcast_interval_ms, _tick)

    async def connect_mme(self) -> None:
        """Connect to MME over S1AP TCP client connection."""
        self._loop = asyncio.get_running_loop()
        local_addr = (self.ip, 0) if self.ip and self.ip != "0.0.0.0" else None
        self._mme_reader, self._mme_writer = await asyncio.open_connection(
            self.mme_ip, self.mme_s1ap_port, local_addr=local_addr
        )
        self._mme_recv_task = asyncio.create_task(self._mme_recv_loop())

    async def connect_x2(self, peer_pci: int, peer_ip: str, peer_port: int = 36422) -> None:
        """Connect to peer eNB over X2AP TCP client connection."""
        self._loop = asyncio.get_running_loop()
        local_addr = (self.ip, 0) if self.ip and self.ip != "0.0.0.0" else None
        reader, writer = await asyncio.open_connection(peer_ip, peer_port, local_addr=local_addr)
        task = asyncio.create_task(self._x2_client_recv_loop(reader, writer, peer_pci))
        self._client_tasks.add(task)
        self._x2_peers[peer_pci] = {
            "writer": writer,
            "reader": reader,
            "ip": peer_ip,
            "port": peer_port,
            "task": task,
        }
        self._x2_writers.append(writer)
        self.active_connections.append(writer)

    async def _x2_client_recv_loop(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter, peer_pci: int
    ) -> None:
        try:
            while self.is_running:
                data = await async_read_frame(reader)
                if not data:
                    break
                await self._process_x2ap_msg(data, writer, peer_pci=peer_pci)
        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.debug(f"eNB#{self.enb_id} X2 client loop error: {e}")

    async def _process_x2ap_msg(
        self, data: bytes, writer: asyncio.StreamWriter, peer_pci: Optional[int] = None
    ) -> None:
        try:
            dec = decode_x2ap_pdu(data)
        except Exception as e:
            logger.error(f"eNB#{self.enb_id} Failed to decode X2AP PDU: {e}")
            return

        proc = dec.get("procedure_code")
        pdu_type = dec.get("pdu_type")

        if proc == X2_PROC_HANDOVER_PREP and pdu_type == "initiatingMessage":
            old_id = dec.get("old_enb_ue_x2ap_id", 1)
            target_enb_ue_id = self._next_enb_ue_id
            self._next_enb_ue_id += 1
            target_teid = 3000 + target_enb_ue_id
            ctx = {
                "enb_ue_s1ap_id": target_enb_ue_id,
                "old_enb_ue_x2ap_id": old_id,
                "mme_ue_s1ap_id": dec.get("mme_ue_s1ap_id", 1),
                "erab_id": 5,
                "target_enb_teid": target_teid,
                "target_enb_ip": self.ip,
                "state": "HANDOVER_PREPARED",
                "is_x2_target": True,
                "peer_writer": writer,
            }
            self.ue_contexts[target_enb_ue_id] = ctx
            self._x2_ue_map[old_id] = target_enb_ue_id

            ack_raw = build_x2ap_handover_request_ack(
                old_enb_ue_x2ap_id=old_id,
                new_enb_ue_x2ap_id=target_enb_ue_id,
                erab_id=5,
                target_enb_ip=self.ip,
                target_enb_teid=target_teid,
            )
            dst_name = f"enb{old_id}" if old_id else "enb_source"
            self._emit_x2ap_trace(src=f"enb{self.cell_id}", dst=dst_name, name="HandoverRequestAcknowledge", raw=ack_raw, writer=writer)
            send_frame(writer, ack_raw)

        elif proc == X2_PROC_HANDOVER_PREP and pdu_type == "successfulOutcome":
            old_id = dec.get("old_enb_ue_x2ap_id", 1)
            new_id = dec.get("new_enb_ue_x2ap_id", 1)
            ctx = self.ue_contexts.get(old_id, {})
            ue_id = ctx.get("ue_id") or self._enb_to_ue_id.get(old_id)

            target_pci = peer_pci or 2
            reconf_mob = build_rrc_connection_reconfiguration_mobility(
                rrc_transaction_identifier=1,
                target_phys_cell_id=target_pci,
                c_rnti=0x4321,
            )
            sn_raw = build_x2ap_sn_status_transfer(
                old_enb_ue_x2ap_id=old_id,
                new_enb_ue_x2ap_id=new_id,
                erab_id=5,
                ul_pdcp_sn=0,
                dl_pdcp_sn=0,
            )
            if ue_id and self.air_client:
                self._send_rrc_dl_dcch(ue_id, reconf_mob, "RRCConnectionReconfiguration")

            self._emit_x2ap_trace(src=f"enb{self.cell_id}", dst=f"enb{target_pci}", name="SNStatusTransfer", raw=sn_raw, writer=writer)
            send_frame(writer, sn_raw)

        elif proc == 27 and pdu_type == "successfulOutcome":
            old_id = dec.get("menb_ue_x2ap_id", 1)
            if old_id not in self.ue_contexts and self.ue_contexts:
                old_id = next(iter(self.ue_contexts.keys()))
            ctx = self.ue_contexts.setdefault(old_id, {})
            ctx["endc_pending"] = True
            ctx["sgnb_ue_x2ap_id"] = dec.get("sgnb_ue_x2ap_id", 2)
            ctx["sgnb_pci"] = peer_pci or self.endc_sgnb_pci
            if dec.get("sgnb_ip"):
                ctx["sgnb_ip"] = dec["sgnb_ip"]
            if dec.get("sgnb_teid") is not None:
                ctx["sgnb_teid"] = dec["sgnb_teid"]
            cg_raw = dec.get("cg_config", b"")
            cg_dec = decode_cg_config(cg_raw) if cg_raw else {}
            ue_id = ctx.get("ue_id") or self._enb_to_ue_id.get(old_id) or next(iter(self._ue_to_enb_id.keys()), None)
            if not ue_id:
                return
            recfg = build_rrc_connection_reconfiguration_endc(
                rrc_transaction_identifier=1,
                nr_scg_config=cg_dec.get("scg_cell_group_config", b""),
                sk_counter=ctx.get("sk_counter", 1),
                nr_rb_config=cg_dec.get("scg_rb_config", b""),
            )
            if self.air_client:
                self._send_rrc_dl_dcch(ue_id, recfg, "RRCConnectionReconfiguration")

        elif proc == X2_PROC_SN_STATUS_TRANSFER:
            pass

        elif proc == X2_PROC_UE_CONTEXT_RELEASE:
            old_id = dec.get("old_enb_ue_x2ap_id", 1)
            self._cancel_inactivity_timer(old_id)
            self.ue_contexts.pop(old_id, None)
            self.handover_completed = True

    async def trigger_x2_handover(self, enb_ue_id: int, target_cell_id: int = 2) -> None:
        """Trigger X2 Handover towards target_cell_id."""
        ctx = self.ue_contexts.get(enb_ue_id, {})
        mme_ue_id = ctx.get("mme_ue_s1ap_id", 1)
        peer = self._x2_peers.get(target_cell_id)
        if not peer:
            raise RuntimeError(f"X2 peer for cell {target_cell_id} not connected")
        x2_req = build_x2ap_handover_request(
            old_enb_ue_x2ap_id=enb_ue_id,
            mme_ue_s1ap_id=mme_ue_id,
            target_cell_id=target_cell_id,
            erab_id=ctx.get("erab_id", 5),
            sgw_ip=ctx.get("sgw_ip", "127.0.0.22"),
            sgw_teid=ctx.get("sgw_teid", 1001),
        )
        self._emit_x2ap_trace(src=f"enb{self.cell_id}", dst=f"enb{target_cell_id}", name="HandoverRequest", raw=x2_req)
        send_frame(peer["writer"], x2_req)

    async def trigger_s1_handover(self, enb_ue_id: int, target_cell_id: int = 2) -> None:
        """Trigger S1 Handover towards target_cell_id."""
        ctx = self.ue_contexts.get(enb_ue_id, {})
        mme_ue_id = ctx.get("mme_ue_s1ap_id", 1)
        h_req = build_handover_required(
            mme_ue_s1ap_id=mme_ue_id,
            enb_ue_s1ap_id=enb_ue_id,
            target_cell_id=target_cell_id,
        )
        self._send_to_mme(h_req)

    def _initiate_sgnb_addition(self, enb_ue_id: int, sgnb_pci: int) -> None:
        """Initiate X2AP SgNB Addition upon Event B1 NR MeasurementReport."""
        ctx = self.ue_contexts.setdefault(enb_ue_id, {})
        if ctx.get("sgnb_added") or ctx.get("endc_pending"):
            return
        ctx["sgnb_added"] = True
        ctx["sgnb_pci"] = sgnb_pci
        sk_counter = ctx.get("sk_counter", 1)
        ctx["sk_counter"] = sk_counter
        k_enb = ctx.get("k_enb")
        k_sgnb = derive_s_kgnb(k_enb, sk_counter) if k_enb else (bytes([0xAA]) * 32)
        ctx["s_kgnb"] = k_sgnb
        erab_id = ctx.get("erab_id", 5)
        cg_info = build_cg_config_info(drb_id=2, eps_bearer_id=erab_id)
        req = build_x2ap_sgnb_addition_request(
            menb_ue_x2ap_id=enb_ue_id,
            erab_id=erab_id,
            qci=9,
            sgw_ip=ctx.get("sgw_ip") or "127.0.0.22",
            sgw_teid=ctx.get("sgw_teid") or 1001,
            k_sgnb=k_sgnb,
            cg_config_info=cg_info,
        )
        self._emit_x2ap_trace(src=f"enb{self.cell_id}", dst=f"sgnb{sgnb_pci}", name="SgNBAdditionRequest", raw=req)
        self._send_to_x2_peer(sgnb_pci, req)

    def _send_to_mme(self, data: bytes, msg_name: Optional[str] = None) -> None:
        if self.is_running and self._mme_writer and not self._mme_writer.is_closing():
            resolved_name = msg_name
            if not resolved_name:
                try:
                    resolved_name = decode_s1ap_pdu(data).get("message_name", "S1AP")
                except Exception:
                    resolved_name = "S1AP"
            self._emit_s1ap_trace(dst="mme", name=resolved_name, raw=data)
        if self._loop and self._loop.is_running():
            self._loop.call_soon_threadsafe(self._do_write_mme, data)
        elif self._mme_writer:
            send_frame(self._mme_writer, data)

    def _do_write_mme(self, data: bytes) -> None:
        if self.is_running and self._mme_writer and not self._mme_writer.is_closing():
            send_frame(self._mme_writer, data)

    def _send_to_writer(self, writer: asyncio.StreamWriter, data: bytes) -> None:
        if self._loop and self._loop.is_running():
            self._loop.call_soon_threadsafe(self._do_write, writer, data)
        elif writer and not writer.is_closing():
            send_frame(writer, data)

    def _do_write(self, writer: asyncio.StreamWriter, data: bytes) -> None:
        if self.is_running and writer and not writer.is_closing():
            send_frame(writer, data)

    def _send_to_x2_peer(self, peer_pci: int, data: bytes) -> None:
        peer = self._x2_peers.get(peer_pci)
        if peer and peer.get("writer"):
            self._send_to_writer(peer["writer"], data)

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

    def _send_s1u_datagram(self, gtp_pkt: bytes, addr: Tuple[str, int]) -> None:
        """Thread-safe dispatch of GTP-U datagrams onto the S1-U asyncio transport."""
        tr = self._s1u_transport
        if tr is None or tr.is_closing():
            return
        loop = getattr(tr, "_loop", None) or self._loop
        if loop and loop.is_running():
            try:
                cur_loop = asyncio.get_running_loop()
            except RuntimeError:
                cur_loop = None
            if cur_loop is loop:
                tr.sendto(gtp_pkt, addr)
            else:
                def _do_send() -> None:
                    if self._s1u_transport is tr and not tr.is_closing():
                        tr.sendto(gtp_pkt, addr)
                loop.call_soon_threadsafe(_do_send)
        else:
            tr.sendto(gtp_pkt, addr)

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

        elif msg_type in ("UL_DRB_DATA", "UL_DRB_MESSAGE"):
            pdu_hex = msg.get("pdu") or msg.get("sdu_hex", "")
            if not pdu_hex:
                return
            ip_bytes = bytes.fromhex(pdu_hex) if isinstance(pdu_hex, str) else pdu_hex
            enb_ue_id = self._ue_to_enb_id.get(ue_id) if ue_id else None
            ctx = self.ue_contexts.get(enb_ue_id) if enb_ue_id else next(iter(self.ue_contexts.values()), None)
            if not ctx or not ctx.get("sgw_ip") or not ctx.get("sgw_teid") or not self._s1u_transport:
                return
            self._reset_inactivity_timer(ctx.get("enb_ue_s1ap_id", 1))
            gtp_pkt = encode_gtpu(teid=ctx["sgw_teid"], payload=ip_bytes, qfi=None, is_dl=False)
            sgw_ip = ctx["sgw_ip"]
            if self.trace_callback:
                ts = self.local_clock.now_ms() if self.local_clock else int(time.time() * 1000)
                self.trace_callback({
                    "proto": "gtp",
                    "src": f"enb{self.enb_id}",
                    "dst": "sgw1",
                    "raw_hex": gtp_pkt.hex(),
                    "ts_sim_ms": ts,
                    "name": "GTP-U G-PDU (UL S1-U)",
                    "udp_sport": self.s1u_port,
                    "udp_dport": self.sgw_s1u_port,
                    "l4": {"src": f"{self.ip}:{self.s1u_port}", "dst": f"{sgw_ip}:{self.sgw_s1u_port}"},
                })
            self._send_s1u_datagram(gtp_pkt, (sgw_ip, self.sgw_s1u_port))
            return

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
                logger.info(f"eNB#{self.enb_id} UL_DCCH rrc_mtype={rrc_mtype}")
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

                elif rrc_mtype == "measurementReport":
                    meas = ul_info.get("meas_results", {})
                    nr_neighbors = meas.get("nr_neighbors", [])
                    if nr_neighbors:
                        sgnb_pci = nr_neighbors[0].get("pci") or self.endc_sgnb_pci
                        if sgnb_pci in self._x2_peers:
                            self._initiate_sgnb_addition(enb_ue_id=enb_ue_id, sgnb_pci=sgnb_pci)
                        return
                    target_pci = meas.get("target_pci", 2)
                    mme_ue_id = ctx.get("mme_ue_s1ap_id") or self._ue_to_mme_id.get(ue_id, enb_ue_id)
                    if not self.prefer_s1_handover and target_pci in self._x2_peers:
                        peer = self._x2_peers[target_pci]
                        x2_req = build_x2ap_handover_request(
                            old_enb_ue_x2ap_id=enb_ue_id,
                            mme_ue_s1ap_id=mme_ue_id,
                            target_cell_id=target_pci,
                            erab_id=ctx.get("erab_id", 5),
                            sgw_ip=ctx.get("sgw_ip", "127.0.0.22"),
                            sgw_teid=ctx.get("sgw_teid", 1001),
                        )
                        self._emit_x2ap_trace(src=f"enb{self.cell_id}", dst=f"enb{target_pci}", name="HandoverRequest", raw=x2_req)
                        self._send_to_x2_peer(target_pci, x2_req)
                    else:
                        h_req = build_handover_required(
                            mme_ue_s1ap_id=mme_ue_id,
                            enb_ue_s1ap_id=enb_ue_id,
                            target_cell_id=target_pci,
                        )
                        self._send_to_mme(h_req)
                    return

                elif rrc_mtype == "rrcConnectionReconfigurationComplete":
                    matched_endc_uid = None
                    for uid, uctx in self.ue_contexts.items():
                        if uctx.get("endc_pending"):
                            matched_endc_uid = uid
                            break

                    if matched_endc_uid is not None:
                        uctx = self.ue_contexts[matched_endc_uid]
                        uctx["endc_pending"] = False
                        self.endc_established = True
                        sgnb_pci = uctx.get("sgnb_pci", self.endc_sgnb_pci)
                        sgnb_ue_id = uctx.get("sgnb_ue_x2ap_id", 2)
                        mme_ue_id = uctx.get("mme_ue_s1ap_id", 1)
                        comp = build_x2ap_sgnb_reconfiguration_complete(
                            menb_ue_x2ap_id=matched_endc_uid,
                            sgnb_ue_x2ap_id=sgnb_ue_id,
                        )
                        self._emit_x2ap_trace(src=f"enb{self.cell_id}", dst=f"sgnb{sgnb_pci}", name="SgNBReconfigurationComplete", raw=comp)
                        self._send_to_x2_peer(sgnb_pci, comp)

                        mod_ind = build_e_rab_modification_indication(
                            mme_ue_s1ap_id=mme_ue_id,
                            enb_ue_s1ap_id=matched_endc_uid,
                            erab_id=uctx.get("erab_id", 5),
                            sgnb_ip=uctx.get("sgnb_ip", "127.0.0.2"),
                            sgnb_teid=uctx.get("sgnb_teid", 5001),
                        )
                        self._send_to_mme(mod_ind, "E-RABModificationIndication")
                        return

                    if ctx.get("pending_erab_release"):
                        rel_erab = ctx.pop("pending_erab_release")
                        rel_res = build_e_rab_release_response(
                            mme_ue_s1ap_id=ctx.get("mme_ue_s1ap_id", 1),
                            enb_ue_s1ap_id=enb_ue_id,
                            erab_id=rel_erab,
                        )
                        self._send_to_mme(rel_res, "E-RABReleaseResponse")
                        return

                    if ctx.get("pending_erab_setup"):
                        ctx["pending_erab_setup"] = False
                        setup_res = build_e_rab_setup_response(
                            mme_ue_s1ap_id=ctx.get("mme_ue_s1ap_id", 1),
                            enb_ue_s1ap_id=enb_ue_id,
                            erab_id=6,
                            enb_ip=self.ip,
                            enb_teid=2002,
                        )
                        self._send_to_mme(setup_res, "E-RABSetupResponse")
                        return
                    matched_uid = None
                    for uid, uctx in list(self.ue_contexts.items()):
                        if uctx.get("is_x2_target") or uctx.get("is_s1_target"):
                            matched_uid = uid
                            break

                    if matched_uid is not None:
                        uctx = self.ue_contexts[matched_uid]
                        uctx["drb_active"] = True
                        if ue_id:
                            self._enb_to_ue_id[matched_uid] = ue_id
                            self._ue_to_enb_id[ue_id] = matched_uid
                            self._ue_to_mme_id[ue_id] = uctx.get("mme_ue_s1ap_id", 1)
                            uctx["ue_id"] = ue_id

                        if uctx.get("is_x2_target"):
                            uctx["is_x2_target"] = False
                            psw_req = build_path_switch_request(
                                enb_ue_s1ap_id=matched_uid,
                                source_mme_ue_s1ap_id=uctx.get("mme_ue_s1ap_id", 1),
                                erab_id=uctx.get("erab_id", 5),
                                enb_ip=self.ip,
                                enb_teid=uctx.get("target_enb_teid", 3000 + matched_uid),
                            )
                            self._send_to_mme(psw_req)
                            self._reset_inactivity_timer(matched_uid)
                            return
                        elif uctx.get("is_s1_target"):
                            uctx["is_s1_target"] = False
                            h_not = build_handover_notify(
                                mme_ue_s1ap_id=uctx.get("mme_ue_s1ap_id", 1),
                                enb_ue_s1ap_id=matched_uid,
                                tac=self.tac,
                                cell_id=self.cell_id,
                            )
                            self._send_to_mme(h_not, "HandoverNotify")
                            self._reset_inactivity_timer(matched_uid)
                            return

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
                    if self.auto_meas_config and not ctx.get("meas_config_sent") and ue_id:
                        ctx["meas_config_sent"] = True
                        meas_recfg = build_rrc_connection_reconfiguration_meas_config(rrc_transaction_identifier=2)
                        self._send_rrc_dl_dcch(ue_id, meas_recfg, "RRCConnectionReconfiguration")
                    if self.enable_endc and not ctx.get("b1_meas_config_sent") and ue_id:
                        ctx["b1_meas_config_sent"] = True
                        b1_recfg = build_rrc_connection_reconfiguration_b1_nr(
                            rrc_transaction_identifier=2,
                            b1_threshold_nr_rsrp=self.b1_threshold_rsrp,
                        )
                        self._send_rrc_dl_dcch(ue_id, b1_recfg, "RRCConnectionReconfiguration")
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
                    cause = pdu_info.get("cause_value", "")
                    if cause != "successful-handover" and ue_id and self.air_client:
                        self._send_rrc_dl_dcch(ue_id, rrc_rel, "RRCConnectionRelease")
                    self._send_to_mme(s1ap_cmp, "UEContextReleaseComplete")
                    ctx = self.ue_contexts.pop(enb_ue_id, None)
                    if ctx:
                        ctx["drb_active"] = False
                        ctx["state"] = "RRC_IDLE"
                    self.handover_completed = True
                    continue

                if proc_code == PROC_PATH_SWITCH_REQUEST:
                    ctx = self.ue_contexts.get(enb_ue_id, {})
                    old_id = ctx.get("old_enb_ue_x2ap_id", 1)
                    peer_writer = ctx.get("peer_writer")
                    if not peer_writer:
                        for p in self._x2_peers.values():
                            peer_writer = p.get("writer")
                            break
                    rel_raw = build_x2ap_ue_context_release(
                        old_enb_ue_x2ap_id=old_id,
                        new_enb_ue_x2ap_id=enb_ue_id,
                    )
                    self._emit_x2ap_trace(src=f"enb{self.cell_id}", dst=f"enb{old_id}", name="UEContextRelease", raw=rel_raw, writer=peer_writer)
                    if peer_writer:
                        send_frame(peer_writer, rel_raw)
                    self.handover_completed = True
                    continue

                if proc_code == S1_PROC_HANDOVER_RES_ALLOC:
                    target_enb_ue_id = self._next_enb_ue_id
                    self._next_enb_ue_id += 1
                    target_teid = 3000 + target_enb_ue_id
                    ctx = {
                        "enb_ue_s1ap_id": target_enb_ue_id,
                        "mme_ue_s1ap_id": mme_ue_id,
                        "erab_id": pdu_info.get("erab_id", 5),
                        "sgw_ip": pdu_info.get("sgw_ip", "127.0.0.22"),
                        "sgw_teid": pdu_info.get("sgw_teid", 1001),
                        "target_enb_teid": target_teid,
                        "enb_s1u_teid": target_teid,
                        "target_enb_ip": self.ip,
                        "state": "HANDOVER_PREPARED",
                        "is_s1_target": True,
                    }
                    self.ue_contexts[target_enb_ue_id] = ctx
                    self._ue_to_mme_id["ue4g_001010000000001"] = mme_ue_id
                    lte_mob = build_rrc_connection_reconfiguration_mobility(
                        rrc_transaction_identifier=1,
                        target_phys_cell_id=self.cell_id,
                        c_rnti=0x4321,
                    )
                    tgt_container = build_target_to_source_container(lte_mob)
                    hack = build_handover_request_ack(
                        mme_ue_s1ap_id=mme_ue_id,
                        enb_ue_s1ap_id=target_enb_ue_id,
                        erab_id=pdu_info.get("erab_id", 5),
                        enb_ip=self.ip,
                        enb_teid=target_teid,
                        target_to_source_container=tgt_container,
                    )
                    self._send_to_mme(hack)
                    continue

                if proc_code == S1_PROC_HANDOVER_PREP:
                    target_pci = 2
                    enb_st = build_enb_status_transfer(
                        mme_ue_s1ap_id=mme_ue_id,
                        enb_ue_s1ap_id=enb_ue_id,
                        erab_id=5,
                    )
                    self._send_to_mme(enb_st)
                    await asyncio.sleep(0.04)
                    reconf_mob = build_rrc_connection_reconfiguration_mobility(
                        rrc_transaction_identifier=1,
                        target_phys_cell_id=target_pci,
                        c_rnti=0x4321,
                    )
                    if ue_id and self.air_client:
                        self._send_rrc_dl_dcch(ue_id, reconf_mob, "RRCConnectionReconfiguration")
                    continue

                if proc_code == PROC_E_RAB_SETUP:
                    ctx = self.ue_contexts.get(enb_ue_id) or next(iter(self.ue_contexts.values()), None)
                    if ctx:
                        ctx["pending_erab_setup"] = True
                        ctx["mme_ue_s1ap_id"] = mme_ue_id
                        rrc_reconf = build_rrc_connection_reconfiguration_dedicated_bearer(drb_id=2, eps_bearer_id=6, qci=1)
                        ue_k = ctx.get("ue_id") or ue_id or "ue1"
                        self._send_rrc_dl_dcch(ue_k, rrc_reconf, "RRCConnectionReconfiguration")
                    continue

                if proc_code == PROC_E_RAB_RELEASE:
                    ctx = self.ue_contexts.get(enb_ue_id) or next(iter(self.ue_contexts.values()), None)
                    rel_erab = pdu_info.get("erab_id") or 6
                    ue_k = (ctx.get("ue_id") if ctx else None) or ue_id or "ue4g_001010000000001"
                    if ctx is not None:
                        ctx["pending_erab_release"] = rel_erab
                        ctx["mme_ue_s1ap_id"] = mme_ue_id
                    if self.air_client:
                        rrc_rel_drb = build_rrc_connection_reconfiguration_release_bearer(
                            rrc_transaction_identifier=2,
                            drb_id=2,
                        )
                        self._send_rrc_dl_dcch(ue_k, rrc_rel_drb, "RRCConnectionReconfiguration")
                    else:
                        rel_res = build_e_rab_release_response(mme_ue_s1ap_id=mme_ue_id, enb_ue_s1ap_id=enb_ue_id, erab_id=rel_erab)
                        self._send_to_mme(rel_res, "E-RABReleaseResponse")
                    continue

                if proc_code == S1_PROC_MME_STATUS_TRANSFER:
                    continue

                if proc_code == 50:
                    ctx = self.ue_contexts.get(enb_ue_id) or next(iter(self.ue_contexts.values()), None)
                    if ctx:
                        ctx["endc_active"] = True
                    self.endc_established = True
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
        self._x2_writers.append(writer)
        try:
            while self.is_running:
                data = await async_read_frame(reader)
                if not data:
                    break
                await self._process_x2ap_msg(data, writer)
        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.debug(f"eNB#{self.enb_id} X2 server conn error: {e}")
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
            if writer in self._x2_writers:
                self._x2_writers.remove(writer)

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
