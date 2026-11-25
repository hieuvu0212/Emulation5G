"""Dual-Mode 5G NR / 4G LTE User Equipment orchestrator (TS 23.501 / TS 23.502 §4.13.6).

Combines a 5G SA protocol stack (UeRrcConnController + UePduManager + SipUeClient over User Plane)
with a 4G LTE protocol stack (Ue4gNode) under one physical UE identity, enabling autonomous
EPS Fallback (Redirection via NR RRCRelease EARFCN -> LTE Attach -> VoLTE SIP/QCI 1, and
Inter-RAT Handover via MobilityFromNRCommand).
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Callable, Dict, Optional, Tuple

from emu5g.epc.sip import SipUeClient, UePduTransport
from emu5g.epc.ue import Ue4gNode
from emu5g.radio.air import AirClient
from emu5g.ue.pdu import UePduManager
from emu5g.ue.rrc_conn import STATE_RRC_CONNECTED, UeRrcConnController
from emu5g.ue.usim import Usim

logger = logging.getLogger(__name__)


class DualModeUe:
    """Unified 5G NR + 4G E-UTRAN UE supporting autonomous EPS Fallback."""

    def __init__(
        self,
        imsi: str,
        k: bytes,
        opc: bytes,
        air_port: int,
        clock: Any,
        sqn: int = 32,
        nr_pci: int = 1,
        earfcn_pci_map: Optional[Dict[int, int]] = None,
        subscribers_path: str = "data/subscribers.yaml",
        enable_full_attach: bool = True,
        trace_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
        position: Tuple[float, float] = (0.0, 0.0),
    ) -> None:
        self.imsi = imsi
        self.k = k
        self.opc = opc
        self.air_port = air_port
        self.clock = clock
        self.sqn = sqn
        self.nr_pci = nr_pci
        self.earfcn_pci_map = earfcn_pci_map or {1850: 2}
        self.subscribers_path = subscribers_path
        self.enable_full_attach = enable_full_attach
        self.trace_callback = trace_callback
        self.position = position

        self.active_rat: str = "NR"
        self.pcscf_ip: Optional[str] = None
        self.pcscf_port: Optional[int] = None
        self._pending_called_user: str = "001010000000002"
        self.redirection_triggered: bool = False
        self.handover_triggered: bool = False
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._fallback_task: Optional[asyncio.Task[Any]] = None

        self.nr_air = AirClient(
            entity_id="ue1",
            entity_type="ue",
            air_port=air_port,
            pci=nr_pci,
            local_clock=clock,
            position=position,
        )
        self.nr_air.connect()
        self.usim = Usim(supi=f"imsi-{imsi}", subscribers_path=subscribers_path)
        self.ue5g_rrc = UeRrcConnController(
            ue_id="ue1",
            clock=clock,
            air_client=self.nr_air,
            usim=self.usim,
            trace_callback=trace_callback,
        )
        self.ue5g_pdu = UePduManager(
            ue_rrc=self.ue5g_rrc,
            ue_nas=self.ue5g_rrc.nas,
            clock=clock,
            trace_callback=trace_callback,
        )
        self.sip_5g: Optional[SipUeClient] = None
        self.ue4g: Optional[Ue4gNode] = None
        self.ue5g_rrc.on_eps_fallback_callback = self._on_eps_fallback

    def update_position(self, pos: Tuple[float, float]) -> None:
        """Update UE physical position across active RAT AirClient."""
        self.position = pos
        if self.active_rat == "NR":
            self.nr_air.update_position(pos[0], pos[1])
        elif self.ue4g and self.ue4g.air_client:
            self.ue4g.air_client.update_position(pos[0], pos[1])

    def start_5g_registration(self, preamble_index: int = 16) -> None:
        """Initiate 5G SA RRC + 5GMM registration."""
        self.ue5g_rrc.start_connection(preamble_index=preamble_index)

    def start_5g_pdu_session(self, dnn: str = "ims", pdu_session_id: int = 1) -> None:
        """Initiate 5G IMS PDU Session establishment."""
        self.ue5g_pdu.initiate_establishment(pdu_session_id=pdu_session_id, dnn=dnn, s_nssai=1, pti=1)

    async def start_5g(self, dnn: str = "ims") -> str:
        """Run 5G SA registration and establish an IMS PDU Session."""
        self._loop = asyncio.get_running_loop()
        self.start_5g_registration()
        for _ in range(100):
            await asyncio.sleep(0.03)
            self.clock.advance_by(10)
            if self.ue5g_rrc.state == STATE_RRC_CONNECTED and self.ue5g_rrc.nas.state == "5GMM-REGISTERED":
                break
        assert self.ue5g_rrc.state == STATE_RRC_CONNECTED
        assert self.ue5g_rrc.nas.state == "5GMM-REGISTERED"

        self.start_5g_pdu_session(dnn=dnn, pdu_session_id=1)
        for _ in range(100):
            await asyncio.sleep(0.03)
            self.clock.advance_by(10)
            sess = self.ue5g_pdu.sessions.get(1)
            if sess and sess.state == "ACTIVE" and sess.drb_id == 1:
                break
        sess = self.ue5g_pdu.sessions.get(1)
        assert sess is not None and sess.state == "ACTIVE" and sess.ue_ip is not None
        return sess.ue_ip

    async def register_sip(self, pcscf_ip: str, pcscf_port: int) -> None:
        """Register IMS SIP user over 5G User Plane."""
        self.pcscf_ip = pcscf_ip
        self.pcscf_port = pcscf_port
        sess = self.ue5g_pdu.sessions[1]
        assert sess.ue_ip is not None
        self.sip_5g = SipUeClient(
            imsi=self.imsi,
            ue_ip=sess.ue_ip,
            trace_callback=self.trace_callback,
            local_clock=self.clock,
            transport=UePduTransport(ue_pdu=self.ue5g_pdu, pdu_session_id=1),
        )
        self.sip_5g.call_id = f"call-5g-{self.imsi}@{sess.ue_ip}"
        await self.sip_5g.start(pcscf_ip, pcscf_port)
        self.sip_5g.register()
        for _ in range(80):
            await asyncio.sleep(0.03)
            self.clock.advance_by(10)
            if self.sip_5g.sip_registered:
                break
        assert self.sip_5g.sip_registered is True

    def start_call(self, called_user: str = "001010000000002") -> None:
        """Start voice call from current RAT; triggers autonomous EPS fallback if gNB requests it."""
        self._pending_called_user = called_user
        if self.active_rat == "EUTRA" and self.ue4g is not None:
            self.ue4g.start_volte_call(called_user=called_user)
        elif self.sip_5g is not None:
            self.sip_5g.start_call(called_user=called_user)

    def end_call(self, called_user: Optional[str] = None) -> None:
        """Terminate active voice call on the current RAT."""
        cu = called_user or self._pending_called_user
        if self.active_rat == "EUTRA" and self.ue4g is not None:
            self.ue4g.end_volte_call(called_user=cu)
        elif self.sip_5g is not None:
            self.sip_5g.end_call(called_user=cu)

    @property
    def call_connected(self) -> bool:
        if self.active_rat == "EUTRA" and self.ue4g is not None:
            return self.ue4g.call_connected and self.ue4g.dedicated_bearer_active
        return bool(self.sip_5g and self.sip_5g.call_connected)

    @property
    def call_closed(self) -> bool:
        if self.active_rat == "EUTRA" and self.ue4g is not None:
            return self.ue4g.call_closed
        return bool(self.sip_5g and self.sip_5g.call_closed)

    def _on_eps_fallback(self, mode: str, info: Dict[str, Any]) -> None:
        """Handle autonomous EPS Fallback indicated by NR RRC (Redirection or Inter-RAT Handover)."""
        if mode == "redirection":
            self.redirection_triggered = True
            earfcn = int(info.get("earfcn", 1850))
            target_pci = self.earfcn_pci_map.get(earfcn, 2)
            logger.info(
                "DualModeUe %s: NR RRCRelease redirection -> E-UTRA EARFCN=%d (PCI=%d)",
                self.imsi,
                earfcn,
                target_pci,
            )
            self._launch_fallback_task(self._run_redirection_to_lte(target_pci))
        elif mode == "handover":
            self.handover_triggered = True
            self._launch_fallback_task(self._finish_handover_volte_call(info))

    def _launch_fallback_task(self, coro: Any) -> None:
        try:
            loop = asyncio.get_running_loop()
            self._loop = loop
            self._fallback_task = loop.create_task(coro)
            return
        except RuntimeError:
            pass
        if self._loop is not None and self._loop.is_running():
            def _schedule() -> None:
                if self._loop is not None and self._loop.is_running():
                    self._fallback_task = self._loop.create_task(coro)
                else:
                    coro.close()
            self._loop.call_soon_threadsafe(_schedule)
        else:
            coro.close()

    async def _run_redirection_to_lte(self, target_pci: int) -> None:
        if self.sip_5g is not None:
            self.sip_5g.stop()
        self.active_rat = "EUTRA"
        if self.ue4g is None:
            self.ue4g = Ue4gNode(
                imsi=self.imsi,
                k=self.k,
                opc=self.opc,
                sqn=self.sqn,
                pci=target_pci,
                air_port=self.air_port,
                enable_full_attach=self.enable_full_attach,
                trace_callback=self.trace_callback,
                local_clock=self.clock,
                position=self.position,
            )
            self.ue4g.connect_air()
        await asyncio.sleep(0.05)
        await self.ue4g.start_attach()
        while not (self.ue4g.state == "ATTACHED" and self.ue4g.drb_active):
            await asyncio.sleep(0.01)

        if self.pcscf_ip and self.pcscf_port:
            self.ue4g.call_id = f"call-volte-{self.imsi}@{self.ue4g.allocated_ip or '10.45.0.2'}"
            await self.ue4g.start_sip_client(self.pcscf_ip, self.pcscf_port)
            self.ue4g.start_sip_registration()
            while not self.ue4g.sip_registered:
                await asyncio.sleep(0.01)
            self.ue4g.start_volte_call(called_user=self._pending_called_user)

    async def _finish_handover_volte_call(self, info: Dict[str, Any]) -> None:
        if self.sip_5g is not None:
            self.sip_5g.stop()
        self.active_rat = "EUTRA"
        nr_sess = self.ue5g_pdu.sessions.get(1)
        nr_ip = nr_sess.ue_ip if nr_sess else None
        if self.ue4g is None:
            self.ue4g = Ue4gNode(
                imsi=self.imsi,
                k=self.k,
                opc=self.opc,
                sqn=self.sqn,
                pci=self.nr_pci,
                air_port=self.air_port,
                enable_full_attach=self.enable_full_attach,
                trace_callback=self.trace_callback,
                local_clock=self.clock,
                position=self.position,
            )
            self.ue4g.connect_air()
            await asyncio.sleep(0.02)
        self.ue4g.apply_interrat_handover(
            lte_rrc_bytes=info["lte_rrc_bytes"],
            k_asme=info["k_asme"],
            allocated_ip=nr_ip,
        )
        if self.pcscf_ip and self.pcscf_port:
            self.ue4g.call_id = f"call-volte-ho-{self.imsi}@{self.ue4g.allocated_ip or '10.45.0.2'}"
            await self.ue4g.start_sip_client(self.pcscf_ip, self.pcscf_port)
            self.ue4g.start_sip_registration()
            while not self.ue4g.sip_registered:
                await asyncio.sleep(0.01)
            self.ue4g.start_volte_call(called_user=self._pending_called_user)

    async def stop(self) -> None:
        """Stop timers, background tasks, SIP clients, and Air connections."""
        if self._fallback_task is not None:
            if not self._fallback_task.done():
                self._fallback_task.cancel()
            try:
                await self._fallback_task
            except asyncio.CancelledError:
                pass
            except Exception:
                pass
            self._fallback_task = None
        if self.sip_5g is not None:
            self.sip_5g.stop()
            self.sip_5g = None
        if self.ue4g is not None:
            self.ue4g.stop()
            self.ue4g = None
        if getattr(self.ue5g_rrc, "nas", None):
            self.ue5g_rrc.nas.cancel_all_timers()
        self.nr_air.close()
