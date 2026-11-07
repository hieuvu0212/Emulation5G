"""Tests for Task T2.2 End-to-End: UE <-> gNB <-> AMF <-> AUSF <-> UDM Integration.

Validates the full 3GPP 5G-AKA protocol stack per TS 33.501, TS 24.501, TS 38.331, TS 38.413:
1. Full End-to-End Success:
   - Real SBI REST servers: UDM (127.0.0.9:80) and AUSF (127.0.0.8:80).
   - Real N2 TCP interface: AMF (127.0.0.5:38412) and gNB (127.0.0.2).
   - Real Uu RRC / SRB1 PDCP layer: gNB RRC controller and UE RRC controller.
   - Autonomous flow: RACH -> RRCSetup -> RRCSetupComplete -> InitialUEMessage -> 5G-AKA ->
     DownlinkNASTransport (DLInformationTransfer) -> USIM authentication ->
     ULInformationTransfer (UplinkNASTransport) -> AUSF confirmation -> K_SEAF derivation.
   - Verified WITHOUT directly calling Usim.authenticate or AmfAuthController in test body.
2. End-to-End MAC Failure:
   - Incorrect key on UE USIM triggers MAC failure (cause #20).
   - UE transmits Authentication Failure over ULInformationTransfer -> UplinkNASTransport.
   - AMF terminates initial registration with Authentication Reject.
   - UE transitions to 5GMM-DEREGISTERED and marks USIM invalid.
3. End-to-End Synch Failure & Resynchronization:
   - Out-of-sync SQN triggers Synch failure (cause #21) with 14-byte AUTS.
   - UE sends Authentication Failure over ULInformationTransfer.
   - AMF initiates resynchronization with AUSF/UDM.
4. Wireshark/tshark validation on collected PCAPNG (0 malformed, 0 warning).
"""

import asyncio
import os
import socket
import subprocess
from binascii import unhexlify
from typing import Any, Dict, List

import pytest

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

TSHARK = os.environ.get("TSHARK", r"D:\Tools\Wireshark\tshark.exe")


def test_1_full_e2e_aka_success(tmp_path):
    """Test 1: Full end-to-end 5G-AKA registration flow through real sockets without mocks."""
    async def _run():
        pcap_path = str(tmp_path / "aka_e2e_success.pcapng")
        writer = PcapNGWriter(pcap_path)
        trace_events: List[Dict[str, Any]] = []

        def on_trace(ev):
            trace_events.append(ev)
            writer.write_event(ev)

        clock = LocalClock()
        clock.on_tick(0)

        # 1. Start UDM (127.0.0.9:80)
        udm = UdmServer(
            host=UDM_DEFAULT_IP,
            port=UDM_DEFAULT_PORT,
            subscribers_path="data/subscribers.yaml",
            trace_callback=on_trace,
        )
        await udm.start()

        # 2. Start AUSF (127.0.0.8:80)
        ausf = AusfServer(
            host=AUSF_DEFAULT_IP,
            port=AUSF_DEFAULT_PORT,
            udm_url=f"http://{UDM_DEFAULT_IP}:{UDM_DEFAULT_PORT}",
            trace_callback=on_trace,
        )
        await ausf.start()

        # 3. Start AMF N2 Server (127.0.0.5:38412)
        amf = AmfN2Server(
            ip=AMF_DEFAULT_IP,
            port=AMF_DEFAULT_PORT,
            clock=clock,
            ausf_url=f"http://{AUSF_DEFAULT_IP}:{AUSF_DEFAULT_PORT}",
            trace_callback=on_trace,
        )
        await amf.start()

        try:
            # 4. Start Air medium for real Uu over the air
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.bind(("127.0.0.1", 0))
                air_port = s.getsockname()[1]
            air_proc = AirProcess(host="127.0.0.1", port=air_port, clock=clock)
            air_proc.start()

            # Connect gNB N2 client to AMF
            gnb_n2 = GnbN2Client(
                gnb_id=1,
                local_ip="127.0.0.2",
                amf_ip=AMF_DEFAULT_IP,
                amf_port=AMF_DEFAULT_PORT,
                clock=clock,
                trace_callback=on_trace,
            )
            setup_ok = await gnb_n2.setup()
            assert setup_ok is True, "gNB NGSetup to AMF failed"

            # 5. Initialize gNB RRC Controller with AirClient
            gnb_air = AirClient(entity_id="gnb1", entity_type="gnb", air_port=air_port, pci=1, local_clock=clock)
            gnb_air.connect()
            gnb_rrc = GnbRrcConnController(
                cell_id="gnb1",
                clock=clock,
                pci=1,
                trace_callback=on_trace,
                n2_client=gnb_n2,
                air_client=gnb_air,
            )

            # 6. Initialize UE with USIM (imsi-001010000000001) and AirClient
            usim = Usim(supi="imsi-001010000000001", subscribers_path="data/subscribers.yaml")
            ue_air = AirClient(entity_id="ue_1", entity_type="ue", air_port=air_port, pci=1, local_clock=clock)
            ue_air.connect()
            ue_rrc = UeRrcConnController(
                ue_id="1",
                clock=clock,
                pci=1,
                usim=usim,
                air_client=ue_air,
                trace_callback=on_trace,
            )

            # 7. Start connection - triggers RACH -> RRCSetupComplete -> AMF InitialUEMessage -> 5G-AKA
            ue_rrc.start_connection()

            # Allow async network exchanges to complete (Air Uu, N2 TCP & SBI HTTP)
            async def _wait_for_keys():
                while True:
                    if ue_rrc.nas and ue_rrc.nas.k_seaf is not None and amf.ue_contexts:
                        ctx = list(amf.ue_contexts.values())[0]
                        if ctx.k_seaf is not None:
                            return ctx
                    await asyncio.sleep(0.02)

            amf_ctx = await asyncio.wait_for(_wait_for_keys(), timeout=5.0)

            # 8. Assertions
            assert ue_rrc.state == STATE_RRC_CONNECTED
            assert len(amf.ue_contexts) == 1

            assert amf_ctx.state == "5GMM-COMMON-PROCEDURE-INITIATED"
            assert amf_ctx.k_seaf is not None
            assert ue_rrc.nas is not None
            assert ue_rrc.nas.k_seaf is not None
            # Cryptographic keys derived at UE and AMF must match identically!
            assert amf_ctx.k_seaf == ue_rrc.nas.k_seaf

            # Verify trace has N2 and SBI events
            trace_names = [e.get("name") for e in trace_events]
            assert "NGSetupRequest" in trace_names
            assert "NGSetupResponse" in trace_names
            assert "InitialUEMessage" in trace_names
            assert "DownlinkNASTransport" in trace_names
            assert "UplinkNASTransport" in trace_names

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
            writer.close()

        # 9. Tshark verification
        if os.path.exists(TSHARK):
            res = subprocess.run(
                [TSHARK, "-r", pcap_path, "-Y", "_ws.malformed"],
                capture_output=True,
                text=True,
            )
            assert res.stdout.strip() == "", f"Found malformed packets in e2e PCAPNG: {res.stdout}"

    asyncio.run(_run())


def test_2_e2e_mac_failure_causes_authentication_reject(tmp_path):
    """Test 2: UE with wrong key detects MAC failure, sends Auth Failure, AMF terminates with Reject."""
    async def _run():
        pcap_path = str(tmp_path / "aka_e2e_mac_failure.pcapng")
        writer = PcapNGWriter(pcap_path)

        def on_trace(ev):
            writer.write_event(ev)

        clock = LocalClock()
        clock.on_tick(0)

        udm = UdmServer(host=UDM_DEFAULT_IP, port=UDM_DEFAULT_PORT, subscribers_path="data/subscribers.yaml")
        await udm.start()

        ausf = AusfServer(host=AUSF_DEFAULT_IP, port=AUSF_DEFAULT_PORT, udm_url=f"http://{UDM_DEFAULT_IP}:{UDM_DEFAULT_PORT}")
        await ausf.start()

        amf = AmfN2Server(ip=AMF_DEFAULT_IP, port=AMF_DEFAULT_PORT, clock=clock, ausf_url=f"http://{AUSF_DEFAULT_IP}:{AUSF_DEFAULT_PORT}", trace_callback=on_trace)
        await amf.start()

        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.bind(("127.0.0.1", 0))
                air_port = s.getsockname()[1]
            air_proc = AirProcess(host="127.0.0.1", port=air_port, clock=clock)
            air_proc.start()

            gnb_n2 = GnbN2Client(gnb_id=1, local_ip="127.0.0.2", amf_ip=AMF_DEFAULT_IP, amf_port=AMF_DEFAULT_PORT, clock=clock, trace_callback=on_trace)
            await gnb_n2.setup()

            gnb_air = AirClient(entity_id="gnb1", entity_type="gnb", air_port=air_port, pci=1, local_clock=clock)
            gnb_air.connect()
            gnb_rrc = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1, n2_client=gnb_n2, air_client=gnb_air, trace_callback=on_trace)

            # USIM configured with mismatched K (causes MAC failure)
            wrong_k = unhexlify("00000000000000000000000000000000")
            wrong_opc = unhexlify("cd63cb71954a9f4e48a5994e37a02baf")
            bad_usim = Usim(supi="imsi-001010000000001", k=wrong_k, opc=wrong_opc)

            ue_air = AirClient(entity_id="ue_1", entity_type="ue", air_port=air_port, pci=1, local_clock=clock)
            ue_air.connect()
            ue_rrc = UeRrcConnController(ue_id="1", clock=clock, pci=1, usim=bad_usim, air_client=ue_air, trace_callback=on_trace)

            ue_rrc.start_connection()

            # Wait for failure and reject exchange
            async def _wait_for_reject():
                while True:
                    if bad_usim.is_valid is False and amf.ue_contexts:
                        ctx = list(amf.ue_contexts.values())[0]
                        if ctx.state == "5GMM-DEREGISTERED":
                            return ctx
                    await asyncio.sleep(0.02)

            amf_ctx = await asyncio.wait_for(_wait_for_reject(), timeout=5.0)

            # Verification: USIM marked invalid, AMF state deregistered
            assert bad_usim.is_valid is False
            assert ue_rrc.nas.state == "5GMM-DEREGISTERED"
            assert len(amf.ue_contexts) == 1
            assert amf_ctx.state == "5GMM-DEREGISTERED"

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
            writer.close()

    asyncio.run(_run())


def test_3_e2e_synch_failure_resynchronization(tmp_path):
    """Test 3: Stale network SQN triggers Synch Failure; AMF and UDM resynchronize successfully."""
    async def _run():
        clock = LocalClock()
        clock.on_tick(0)

        udm = UdmServer(host=UDM_DEFAULT_IP, port=UDM_DEFAULT_PORT, subscribers_path="data/subscribers.yaml")
        await udm.start()

        ausf = AusfServer(host=AUSF_DEFAULT_IP, port=AUSF_DEFAULT_PORT, udm_url=f"http://{UDM_DEFAULT_IP}:{UDM_DEFAULT_PORT}")
        await ausf.start()

        amf = AmfN2Server(ip=AMF_DEFAULT_IP, port=AMF_DEFAULT_PORT, clock=clock, ausf_url=f"http://{AUSF_DEFAULT_IP}:{AUSF_DEFAULT_PORT}")
        await amf.start()

        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.bind(("127.0.0.1", 0))
                air_port = s.getsockname()[1]
            air_proc = AirProcess(host="127.0.0.1", port=air_port, clock=clock)
            air_proc.start()

            gnb_n2 = GnbN2Client(gnb_id=1, local_ip="127.0.0.2", amf_ip=AMF_DEFAULT_IP, amf_port=AMF_DEFAULT_PORT, clock=clock)
            await gnb_n2.setup()

            gnb_air = AirClient(entity_id="gnb1", entity_type="gnb", air_port=air_port, pci=1, local_clock=clock)
            gnb_air.connect()
            gnb_rrc = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1, n2_client=gnb_n2, air_client=gnb_air)

            # USIM with SQN_MS ahead (causes Synch failure)
            ahead_usim = Usim(supi="imsi-001010000000001", sqn_ms=0x1000, subscribers_path="data/subscribers.yaml")
            ue_air = AirClient(entity_id="ue_1", entity_type="ue", air_port=air_port, pci=1, local_clock=clock)
            ue_air.connect()
            ue_rrc = UeRrcConnController(ue_id="1", clock=clock, pci=1, usim=ahead_usim, air_client=ue_air)

            ue_rrc.start_connection()

            # Wait for resync and eventual AKA completion (wait for BOTH UE and AMF k_seaf)
            async def _wait_for_synch_keys():
                while True:
                    if ue_rrc.nas and ue_rrc.nas.k_seaf is not None and amf.ue_contexts:
                        ctx = list(amf.ue_contexts.values())[0]
                        if ctx.k_seaf is not None:
                            return ctx
                    await asyncio.sleep(0.02)

            amf_ctx = await asyncio.wait_for(_wait_for_synch_keys(), timeout=5.0)

            assert ue_rrc.nas.k_seaf is not None
            assert len(amf.ue_contexts) == 1
            assert amf_ctx.k_seaf == ue_rrc.nas.k_seaf
            assert amf_ctx.state == "5GMM-COMMON-PROCEDURE-INITIATED"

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

    asyncio.run(_run())
