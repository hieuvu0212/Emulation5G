"""4G LTE eNodeB (eNB) Network Function Entity (TS 36.300 / TS 36.413 / TS 36.423 / TS 36.331).

Task T7.1 & T7.2a:
- Binds to IP loopback 127.0.0.20.
- Interfaces:
  - S1-MME: TCP 36412 (S1AP towards MME)
  - S1-U: UDP 2152 (GTPv1-U towards SGW)
  - X2: TCP 36422 (X2AP towards peer eNB)
  - Uu: TCP 36401 (Uu radio link towards Air simulation)
- Broadcasts MIB, SIB1..3, SIB6, SIB7.
- Handles RRC Connection Request (Msg3) -> RRC Connection Setup (Msg4) -> RRC Connection Setup Complete (Msg5).
- Encapsulates NAS Attach Request into S1AP InitialUEMessage (PPID 18) towards MME.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Dict, List, Optional, Tuple

from emu5g.epc.rrc import (
    build_mib,
    build_rrc_connection_setup,
    build_sib1,
    build_system_information,
    decode_rrc_connection_request,
    decode_rrc_connection_setup_complete,
)
from emu5g.epc.s1ap import (
    build_initial_ue_message,
    build_uplink_nas_transport,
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

        self.plmn_id_bytes = plmn_to_bytes(mcc, mnc)

        self._s1ap_server: Optional[asyncio.Server] = None
        self._x2ap_server: Optional[asyncio.Server] = None
        self._uu_server: Optional[asyncio.Server] = None
        self._s1u_transport: Optional[asyncio.DatagramTransport] = None
        self.is_running: bool = False
        self.active_connections: List[asyncio.StreamWriter] = []

        self._next_enb_ue_id = 1
        self.ue_contexts: Dict[int, Dict[str, Any]] = {}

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

    def on_udp_datagram(self, data: bytes, addr: Tuple[str, int]) -> None:
        pass

    async def start(self) -> None:
        """Start listening on eNB interfaces."""
        if self.is_running:
            return

        loop = asyncio.get_running_loop()

        self._s1ap_server = await asyncio.start_server(
            self._handle_s1ap_conn, host=self.ip, port=self.s1ap_port
        )
        self._x2ap_server = await asyncio.start_server(
            self._handle_x2ap_conn, host=self.ip, port=self.x2ap_port
        )
        self._uu_server = await asyncio.start_server(
            self._handle_uu_conn, host=self.ip, port=self.uu_port
        )
        t, _ = await loop.create_datagram_endpoint(
            lambda: _EnbUdpProtocol(self),
            local_addr=(self.ip, self.s1u_port),
        )
        self._s1u_transport = t
        self.is_running = True
        logger.info(f"eNB#{self.enb_id} started on {self.ip}")

    async def stop(self) -> None:
        """Gracefully stop eNB servers."""
        self.is_running = False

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

        logger.info(f"eNB#{self.enb_id} stopped")

    async def _handle_s1ap_conn(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.active_connections.append(writer)
        try:
            while self.is_running:
                data = await reader.read(4096)
                if not data:
                    break
        except Exception:
            pass
        finally:
            try:
                writer.close()
                await asyncio.wait_for(writer.wait_closed(), timeout=0.2)
            except Exception:
                pass
            if writer in self.active_connections:
                self.active_connections.remove(writer)

    async def _handle_x2ap_conn(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.active_connections.append(writer)
        try:
            while self.is_running:
                data = await reader.read(4096)
                if not data:
                    break
        except Exception:
            pass
        finally:
            try:
                writer.close()
                await asyncio.wait_for(writer.wait_closed(), timeout=0.2)
            except Exception:
                pass
            if writer in self.active_connections:
                self.active_connections.remove(writer)

    async def _handle_uu_conn(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.active_connections.append(writer)
        try:
            while self.is_running:
                data = await reader.read(4096)
                if not data:
                    break
        except Exception:
            pass
        finally:
            try:
                writer.close()
                await asyncio.wait_for(writer.wait_closed(), timeout=0.2)
            except Exception:
                pass
            if writer in self.active_connections:
                self.active_connections.remove(writer)
