"""End-to-End 5GS Registration Scenario Runner (Task T2.5b per TS 23.502 §4.2.2.2.2).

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
"""

import asyncio
import logging
import os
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
) -> Dict[str, Any]:
    """Execute full 5GS registration scenario end-to-end."""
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
    udm = UdmServer(host=UDM_DEFAULT_IP, port=UDM_DEFAULT_PORT, subscribers_path=subscribers_path)
    await udm.start()

    ausf = AusfServer(host=AUSF_DEFAULT_IP, port=AUSF_DEFAULT_PORT, udm_url=f"http://{UDM_DEFAULT_IP}:{UDM_DEFAULT_PORT}")
    await ausf.start()

    amf = AmfN2Server(
        ip=AMF_DEFAULT_IP,
        port=AMF_DEFAULT_PORT,
        clock=clock,
        ausf_url=f"http://{AUSF_DEFAULT_IP}:{AUSF_DEFAULT_PORT}",
        trace_callback=_on_trace,
        auto_smc=True,
        auto_ics=True,
        auto_accept=True,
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
    ue_air = AirClient(entity_id="ue_1", entity_type="ue", air_port=air_port, pci=1, local_clock=clock)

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

        # 4. Connect UE and trigger connection
        usim = Usim(supi=supi, subscribers_path=subscribers_path)
        ue_air.connect()
        ue_rrc = UeRrcConnController(
            ue_id="1",
            clock=clock,
            pci=1,
            usim=usim,
            air_client=ue_air,
            trace_callback=_on_trace,
            require_ciphering=True,
        )

        ue_rrc.start_connection()

        # 5. Wait for full Registration Complete and 5GMM-REGISTERED state
        async def _wait_registered():
            while True:
                amf_ctx = list(amf.ue_contexts.values())[0] if amf.ue_contexts else None
                if (
                    ue_rrc.state == STATE_RRC_CONNECTED
                    and ue_rrc.fgmm_state == "5GMM-REGISTERED"
                    and amf_ctx
                    and amf_ctx.state == "5GMM-REGISTERED"
                    and amf_ctx.ics_response_received
                ):
                    return amf_ctx
                await asyncio.sleep(0.02)

        amf_ctx = await asyncio.wait_for(_wait_registered(), timeout=timeout_s)
        duration_s = time.perf_counter() - start_real_time

        c_rnti = ue_rrc.c_rnti
        gnb_ctx = gnb_rrc.ue_contexts.get(c_rnti, {})

        return {
            "status": "SUCCESS",
            "duration_s": duration_s,
            "trace_events": trace_events,
            "amf_ue_context": amf_ctx,
            "gnb_ue_context": gnb_ctx,
            "ue_rrc": ue_rrc,
            "pcapng_path": pcapng_output_path,
        }

    finally:
        try:
            ue_air.close()
            gnb_air.close()
            air_proc.stop()
        except Exception:
            pass
        await gnb_n2.disconnect()
        await amf.stop()
        await ausf.stop()
        await udm.stop()
        if writer:
            writer.close()
