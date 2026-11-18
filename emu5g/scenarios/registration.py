"""End-to-End 5GS Registration Scenario Runner (Task T2.5b per TS 23.502 §4.2.2.2.2, T2.6 edge cases).

Executes full registration procedure from cell camping through:
- RACH Msg1 -> Msg2 -> Msg3 -> Msg4 (RRCSetup)
- RRCSetupComplete with Registration Request (SUCI null-scheme)
- InitialUEMessage over NGAP N2
- 5G AKA Authentication (UDM -> AUSF -> AMF -> UE)
- NAS Security Mode Control (SMC -> Complete)
- NGAP InitialContextSetupRequest (carrying protected Registration Accept)
- AS Security Activation (RRC SecurityModeCommand -> Complete)
- UE Radio Capability Transfer (Enquiry -> Information -> NGAP Indication)
- RRCReconfiguration (SRB2 setup + dedicatedNAS-MessageList [Registration Accept])
- RRCReconfigurationComplete
- NGAP InitialContextSetupResponse
- ULInformationTransfer with Registration Complete -> UplinkNASTransport
- Both UE and AMF transition to 5GMM-REGISTERED, RRC_CONNECTED.
- Supports multi-UE concurrent runs, unknown subscriber 404 rejection, NF failure/kill fallback.
"""

import asyncio
import logging
import os
import secrets
import socket
import time
from typing import Any, Callable, Dict, List, Optional

from emu5g.amf.n2 import AMF_DEFAULT_IP, AMF_DEFAULT_PORT, AmfN2Server
from emu5g.ausf.ue_auth import AUSF_DEFAULT_IP, AUSF_DEFAULT_PORT, AusfServer
from emu5g.collector.pcapng import PcapNGWriter
from emu5g.common.simclock import LocalClock
from emu5g.gnb.n2 import GnbN2Client
from emu5g.gnb.rrc_conn import GnbRrcConnController
from emu5g.radio.air import AirClient, AirProcess
from emu5g.udm.ueau import UDM_DEFAULT_IP, UDM_DEFAULT_PORT, UdmServer
from emu5g.ue.rrc_conn import STATE_RRC_CONNECTED, UeRrcConnController
from emu5g.ue.usim import Usim

logger = logging.getLogger(__name__)


async def run_registration_scenario(
    clock: Optional[LocalClock] = None,
    pcapng_output_path: Optional[str] = None,
    trace_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
    supi: str = "imsi-001010000000001",
    subscribers_path: str = "data/subscribers.yaml",
    timeout_s: float = 6.0,
    ue_configs: Optional[List[Dict[str, Any]]] = None,
    ausf_url: Optional[str] = None,
    secondary_ausf_url: Optional[str] = None,
    start_udm: bool = True,
    start_ausf: bool = True,
    hook_after_initial_ue: Optional[Callable[[], Any]] = None,
    seed: Optional[int] = None,
    sbi_real_timeout_s: float = 30.0,
) -> Dict[str, Any]:
    """Execute full 5GS registration scenario end-to-end with single or multiple UEs."""
    if clock is None:
        clock = LocalClock()

    writer = None
    if pcapng_output_path:
        os.makedirs(os.path.dirname(os.path.abspath(pcapng_output_path)), exist_ok=True)
        writer = PcapNGWriter(pcapng_output_path)

    trace_events: List[Dict[str, Any]] = []

    def _on_trace(event: Dict[str, Any]) -> None:
        trace_events.append(event)
        if writer:
            writer.write_event(event)
        if trace_callback:
            trace_callback(event)

    # 1. Start core NFs
    udm: Optional[UdmServer] = None
    if start_udm:
        udm = UdmServer(host=UDM_DEFAULT_IP, port=UDM_DEFAULT_PORT, subscribers_path=subscribers_path)
        await udm.start()

    ausf: Optional[AusfServer] = None
    if start_ausf:
        ausf = AusfServer(host=AUSF_DEFAULT_IP, port=AUSF_DEFAULT_PORT, udm_url=f"http://{UDM_DEFAULT_IP}:{UDM_DEFAULT_PORT}")
        await ausf.start()

    target_ausf_url = ausf_url or f"http://{AUSF_DEFAULT_IP}:{AUSF_DEFAULT_PORT}"
    amf = AmfN2Server(
        ip=AMF_DEFAULT_IP,
        port=AMF_DEFAULT_PORT,
        clock=clock,
        ausf_url=target_ausf_url,
        secondary_ausf_url=secondary_ausf_url,
        trace_callback=_on_trace,
        auto_smc=True,
        auto_ics=True,
        auto_accept=True,
        sbi_real_timeout_s=sbi_real_timeout_s,
    )
    await amf.start()

    # 2. Start Air medium
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        air_port = s.getsockname()[1]
    air_proc = AirProcess(host="127.0.0.1", port=air_port, clock=clock)
    air_proc.start()

    # 3. Connect gNodeB
    gnb_n2 = GnbN2Client(
        gnb_id=1,
        local_ip="127.0.0.2",
        amf_ip=AMF_DEFAULT_IP,
        amf_port=AMF_DEFAULT_PORT,
        clock=clock,
        trace_callback=_on_trace,
    )
    gnb_air = AirClient(entity_id="gnb1", entity_type="gnb", air_port=air_port, pci=1, local_clock=clock)

    # Prepare UE configs
    if ue_configs is None:
        ue_configs = [{"ue_id": "1", "entity_id": "ue_1", "supi": supi}]

    ue_airs: List[AirClient] = []
    ue_rrcs: List[UeRrcConnController] = []

    start_real_time = time.perf_counter()

    try:
        assert await gnb_n2.setup() is True
        gnb_air.connect()
        gnb_rrc = GnbRrcConnController(
            cell_id="gnb1",
            clock=clock,
            pci=1,
            trace_callback=_on_trace,
            n2_client=gnb_n2,
            air_client=gnb_air,
            require_ciphering=True,
            auto_capability_enquiry=True,
        )

        # 4. Connect UEs and trigger connection
        for cfg in ue_configs:
            u_id = str(cfg.get("ue_id", "1"))
            e_id = cfg.get("entity_id", f"ue_{u_id}")
            u_supi = cfg.get("supi", supi)
            u_sub_path = cfg.get("subscribers_path", subscribers_path)
            u_air = AirClient(entity_id=e_id, entity_type="ue", air_port=air_port, pci=1, local_clock=clock)
            u_air.connect()
            u_usim = Usim(supi=u_supi, subscribers_path=u_sub_path)
            u_rrc = UeRrcConnController(
                ue_id=e_id,
                clock=clock,
                pci=1,
                usim=u_usim,
                air_client=u_air,
                trace_callback=_on_trace,
                require_ciphering=True,
            )
            ue_airs.append(u_air)
            ue_rrcs.append(u_rrc)

        # Trigger hook if provided when initial message arrives
        if hook_after_initial_ue is not None:
            orig_send_init = gnb_n2.send_initial_ue_message

            async def _hooked_send_init(*args, **kwargs):
                res = await orig_send_init(*args, **kwargs)
                try:
                    import inspect
                    sig = inspect.signature(hook_after_initial_ue)
                    if len(sig.parameters) > 0:
                        hk = hook_after_initial_ue(ausf)
                    else:
                        hk = hook_after_initial_ue()
                    if asyncio.iscoroutine(hk):
                        await hk
                except Exception as e:
                    logger.warning(f"hook_after_initial_ue error: {e}")
                return res

            gnb_n2.send_initial_ue_message = _hooked_send_init

        # Start all UE connections (random preamble selection per TS 38.321 §5.1.2)
        for idx, u_rrc in enumerate(ue_rrcs):
            cfg = ue_configs[idx] if idx < len(ue_configs) else {}
            preamble = cfg.get("preamble_index")
            if preamble is None:
                if seed is not None:
                    preamble = (seed + idx) % 64
                else:
                    preamble = secrets.randbelow(64)
            u_rrc.start_connection(preamble_index=preamble)

        # 5. Wait for full Registration Complete or Rejection
        async def _wait_outcome():
            while True:
                # Check for reject condition on any UE
                for u in ue_rrcs:
                    if u.last_registration_reject_cause is not None:
                        return {
                            "status": "REJECTED",
                            "reject_cause": u.last_registration_reject_cause,
                            "rejected_ue": u,
                        }

                # Check for success condition on all UEs
                all_success = True
                for u in ue_rrcs:
                    amf_matched = None
                    for c in amf.ue_contexts.values():
                        if c.supi == u.usim.supi and c.state == "5GMM-REGISTERED" and c.ics_response_received:
                            amf_matched = c
                            break
                    if not (
                        u.state == STATE_RRC_CONNECTED
                        and u.fgmm_state == "5GMM-REGISTERED"
                        and amf_matched is not None
                    ):
                        all_success = False
                        break

                if all_success:
                    return {"status": "SUCCESS"}

                await asyncio.sleep(0.02)
                # Virtual clock advances when no messages are in flight on Air (Review 37 §5.2)
                air_in_flight = air_proc.has_messages_in_flight() if air_proc is not None else False
                wait_rar = any(getattr(getattr(u, "rach_controller", None), "state", None) == "WAIT_RAR" for u in ue_rrcs)
                in_flight = air_in_flight or wait_rar
                if not in_flight:
                    if hasattr(clock, "on_tick"):
                        clock.on_tick(clock.now_ms() + 20)
                    elif hasattr(clock, "advance_by"):
                        clock.advance_by(20)

        outcome = await asyncio.wait_for(_wait_outcome(), timeout=timeout_s)
        duration_s = time.perf_counter() - start_real_time

        # Collect context mappings
        primary_ue = ue_rrcs[0]
        c_rnti_primary = primary_ue.c_rnti
        primary_gnb_ctx = gnb_rrc.ue_contexts.get(c_rnti_primary, {})
        primary_amf_ctx = list(amf.ue_contexts.values())[0] if amf.ue_contexts else None

        result: Dict[str, Any] = {
            "status": outcome["status"],
            "duration_s": duration_s,
            "trace_events": trace_events,
            "amf_ue_context": primary_amf_ctx,
            "gnb_ue_context": primary_gnb_ctx,
            "ue_rrc": primary_ue,
            "ue_rrcs": ue_rrcs,
            "amf_ue_contexts": list(amf.ue_contexts.values()),
            "gnb_ue_contexts": list(gnb_rrc.ue_contexts.values()),
            "amf_server": amf,
            "ausf_server": ausf,
            "udm_server": udm,
            "pcapng_path": pcapng_output_path,
        }
        if "reject_cause" in outcome:
            result["reject_cause"] = outcome["reject_cause"]
            result["rejected_ue"] = outcome.get("rejected_ue")

        return result

    finally:
        for u in ue_rrcs:
            try:
                u.stop()
            except Exception:
                pass
        for u_air in ue_airs:
            try:
                u_air.close()
            except Exception:
                pass
        try:
            gnb_air.close()
            air_proc.stop()
        except Exception:
            pass
        await gnb_n2.disconnect()
        await amf.stop()
        if ausf is not None:
            await ausf.stop()
        if udm is not None:
            await udm.stop()
        if clock is not None and hasattr(clock, "close"):
            try:
                clock.close()
            except Exception:
                pass
        if writer:
            writer.close()
