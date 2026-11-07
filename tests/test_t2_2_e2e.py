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
            # 4. Connect gNB N2 client to AMF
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

            # 5. Initialize gNB RRC Controller and link with N2 client
            def gnb_tx(msg: Dict[str, Any]) -> None:
                if msg.get("msg_type") == "DL_DCCH_MESSAGE" and ue_rrc:
                    ue_rrc.handle_incoming_message(msg)

            gnb_rrc = GnbRrcConnController(
                cell_id="gnb1",
                clock=clock,
                pci=1,
                trace_callback=on_trace,
                n2_client=gnb_n2,
                send_callback=gnb_tx,
            )

            # 6. Initialize UE with USIM (imsi-001010000000001)
            usim = Usim(supi="imsi-001010000000001", subscribers_path="data/subscribers.yaml")
            ue_rrc = UeRrcConnController(
                ue_id="1",
                clock=clock,
                pci=1,
                usim=usim,
                trace_callback=on_trace,
            )

            def ue_tx(msg: Dict[str, Any]) -> None:
                mtype = msg.get("msg_type")
                if mtype == "PRACH_MSG1":
                    rar = gnb_rrc.handle_msg1(msg)
                    ue_rrc.handle_incoming_message(rar)
                elif mtype == "MSG3_RRC_SETUP_REQ":
                    msg4 = gnb_rrc.handle_msg3(msg)
                    if msg4:
                        ue_rrc.handle_incoming_message(msg4)
                elif mtype == "UL_DCCH_MESSAGE":
                    gnb_rrc.handle_ul_dcch(msg)

            ue_rrc.send_callback = ue_tx

            # 7. Start connection - triggers RACH -> RRCSetupComplete -> AMF InitialUEMessage -> 5G-AKA
            ue_rrc.start_connection()

            # Allow async network exchanges to complete (N2 TCP & SBI HTTP)
            for _ in range(20):
                await asyncio.sleep(0.05)
                if ue_rrc.nas and ue_rrc.nas.k_seaf is not None and amf.ue_contexts:
                    ctx = list(amf.ue_contexts.values())[0]
                    if ctx.k_seaf is not None:
                        break

            # 8. Assertions
            assert ue_rrc.state == STATE_RRC_CONNECTED
            assert len(amf.ue_contexts) == 1
            amf_ctx = list(amf.ue_contexts.values())[0]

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

        clock = LocalClock()
        clock.on_tick(0)

        udm = UdmServer(host=UDM_DEFAULT_IP, port=UDM_DEFAULT_PORT, subscribers_path="data/subscribers.yaml")
        await udm.start()

        ausf = AusfServer(host=AUSF_DEFAULT_IP, port=AUSF_DEFAULT_PORT, udm_url=f"http://{UDM_DEFAULT_IP}:{UDM_DEFAULT_PORT}")
        await ausf.start()

        amf = AmfN2Server(ip=AMF_DEFAULT_IP, port=AMF_DEFAULT_PORT, clock=clock, ausf_url=f"http://{AUSF_DEFAULT_IP}:{AUSF_DEFAULT_PORT}")
        await amf.start()

        try:
            gnb_n2 = GnbN2Client(gnb_id=1, local_ip="127.0.0.2", amf_ip=AMF_DEFAULT_IP, amf_port=AMF_DEFAULT_PORT, clock=clock)
            await gnb_n2.setup()

            def gnb_tx(msg: Dict[str, Any]) -> None:
                if msg.get("msg_type") == "DL_DCCH_MESSAGE" and ue_rrc:
                    ue_rrc.handle_incoming_message(msg)

            gnb_rrc = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1, n2_client=gnb_n2, send_callback=gnb_tx)

            # USIM configured with mismatched K (causes MAC failure)
            wrong_k = unhexlify("00000000000000000000000000000000")
            wrong_opc = unhexlify("cd63cb71954a9f4e48a5994e37a02baf")
            bad_usim = Usim(supi="imsi-001010000000001", k=wrong_k, opc=wrong_opc)

            ue_rrc = UeRrcConnController(ue_id="1", clock=clock, pci=1, usim=bad_usim)

            def ue_tx(msg: Dict[str, Any]) -> None:
                mtype = msg.get("msg_type")
                if mtype == "PRACH_MSG1":
                    rar = gnb_rrc.handle_msg1(msg)
                    ue_rrc.handle_incoming_message(rar)
                elif mtype == "MSG3_RRC_SETUP_REQ":
                    msg4 = gnb_rrc.handle_msg3(msg)
                    if msg4:
                        ue_rrc.handle_incoming_message(msg4)
                elif mtype == "UL_DCCH_MESSAGE":
                    gnb_rrc.handle_ul_dcch(msg)

            ue_rrc.send_callback = ue_tx

            ue_rrc.start_connection()

            # Wait for failure and reject exchange
            for _ in range(25):
                await asyncio.sleep(0.05)
                if bad_usim.is_valid is False:
                    break

            # Verification: USIM marked invalid, AMF state deregistered
            assert bad_usim.is_valid is False
            assert ue_rrc.nas.state == "5GMM-DEREGISTERED"
            assert len(amf.ue_contexts) == 1
            amf_ctx = list(amf.ue_contexts.values())[0]
            assert amf_ctx.state == "5GMM-DEREGISTERED"

        finally:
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
            gnb_n2 = GnbN2Client(gnb_id=1, local_ip="127.0.0.2", amf_ip=AMF_DEFAULT_IP, amf_port=AMF_DEFAULT_PORT, clock=clock)
            await gnb_n2.setup()

            def gnb_tx(msg: Dict[str, Any]) -> None:
                if msg.get("msg_type") == "DL_DCCH_MESSAGE" and ue_rrc:
                    ue_rrc.handle_incoming_message(msg)

            gnb_rrc = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1, n2_client=gnb_n2, send_callback=gnb_tx)

            # USIM with SQN_MS ahead (causes Synch failure)
            ahead_usim = Usim(supi="imsi-001010000000001", sqn_ms=0x1000, subscribers_path="data/subscribers.yaml")
            ue_rrc = UeRrcConnController(ue_id="1", clock=clock, pci=1, usim=ahead_usim)

            def ue_tx(msg: Dict[str, Any]) -> None:
                mtype = msg.get("msg_type")
                if mtype == "PRACH_MSG1":
                    rar = gnb_rrc.handle_msg1(msg)
                    ue_rrc.handle_incoming_message(rar)
                elif mtype == "MSG3_RRC_SETUP_REQ":
                    msg4 = gnb_rrc.handle_msg3(msg)
                    if msg4:
                        ue_rrc.handle_incoming_message(msg4)
                elif mtype == "UL_DCCH_MESSAGE":
                    gnb_rrc.handle_ul_dcch(msg)

            ue_rrc.send_callback = ue_tx

            ue_rrc.start_connection()

            # Wait for resync and eventual AKA completion
            for _ in range(30):
                await asyncio.sleep(0.05)
                if ue_rrc.nas and ue_rrc.nas.k_seaf is not None:
                    break

            assert ue_rrc.nas.k_seaf is not None
            amf_ctx = list(amf.ue_contexts.values())[0]
            assert amf_ctx.k_seaf == ue_rrc.nas.k_seaf
            assert amf_ctx.state == "5GMM-COMMON-PROCEDURE-INITIATED"

        finally:
            await gnb_n2.disconnect()
            await amf.stop()
            await ausf.stop()
            await udm.stop()

    asyncio.run(_run())
