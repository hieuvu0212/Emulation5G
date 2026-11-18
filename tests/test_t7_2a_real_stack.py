"""Task 6 (Story 7 / T7.2a): 4G EPC Real Stack Integration Test over Sockets.

Verifies over real sockets:
1. HssNode running real TCP Diameter S6a server.
2. MmeNode running real TCP S1AP server and connecting to HSS over real S6a TCP socket.
3. EnbNode connected to MME over real S1AP TCP socket and to AirProcess medium.
4. Standalone Ue4gNode connected to AirProcess medium initiating Attach procedure.
5. 4-step RACH and RRC Connection establishment (Msg1-Msg5).
6. EPS-AKA mutual authentication and NAS Security Mode Control.
7. Wireshark/tshark validates real wire packets on pcapng collector:
   - S1AP InitialUEMessage (procedureCode 12)
   - Diameter S6a AIR & AIA (Command-Code 318)
   - S1AP DownlinkNASTransport (procedureCode 11)
   - S1AP UplinkNASTransport (procedureCode 13)
   - 0 Malformed packets.
"""

from __future__ import annotations

import asyncio
import os
import socket
import subprocess
import time
from typing import Any, Dict
import pytest

from emu5g.collector.pcapng import PcapNGWriter
from emu5g.common.simclock import LocalClock
from emu5g.epc.enb import EnbNode
from emu5g.epc.hss import HssNode
from emu5g.epc.mme import MmeNode
from emu5g.epc.ue import Ue4gNode
from emu5g.radio.air import AirProcess

TSHARK = os.environ.get("TSHARK", r"D:\Tools\Wireshark\tshark.exe")


def test_t7_2a_4g_real_stack_attach_e2e(tmp_path):
    """End-to-end integration test of 4G eNB, MME, HSS, and UE over real sockets."""
    async def _test():
        clock = LocalClock()
        pcapng_path = str(tmp_path / "t7_2a_epc_real_stack.pcapng")
        writer = PcapNGWriter(pcapng_path)

        def _on_trace(event: Dict[str, Any]) -> None:
            writer.write_event(event)

        # 1. Start AirProcess on free port
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            air_port = s.getsockname()[1]

        air_config = {
            "rach": {
                "ra_response_window_ms": 100,
            }
        }
        air_proc = AirProcess(host="127.0.0.1", port=air_port, clock=clock, config=air_config)
        air_proc.start()

        # 2. Start HSS on real TCP Diameter S6a interface
        hss = HssNode(
            ip="127.0.0.24",
            s6a_port=0,
            hss_id=1,
            trace_callback=_on_trace,
            local_clock=clock,
        )
        await hss.start()

        # Register UE credentials in HSS
        imsi = "001010000000001"
        k = bytes.fromhex("00112233445566778899aabbccddeeff")
        opc = bytes.fromhex("000102030405060708090a0b0c0d0e0f")
        hss.register_subscriber(imsi=imsi, k=k, opc=opc, sqn=32)

        # 3. Start MME on real S1AP TCP interface, pointing to HSS TCP socket
        mme = MmeNode(
            ip="127.0.0.21",
            s1ap_port=0,
            s6a_port=0,
            mme_id=1,
            hss_ip="127.0.0.24",
            hss_s6a_port=hss.s6a_port,
            trace_callback=_on_trace,
            local_clock=clock,
        )
        await mme.start()

        # 4. Start eNB, connect to MME over TCP S1AP and AirProcess
        enb = EnbNode(
            ip="127.0.0.20",
            s1ap_port=0,
            enb_id=1,
            cell_id=1,
            mme_ip="127.0.0.21",
            mme_s1ap_port=mme.s1ap_port,
            trace_callback=_on_trace,
            local_clock=clock,
        )
        await enb.start()
        enb.setup_air(air_port=air_port, local_clock=clock)
        await enb.connect_mme()

        # 5. Start standalone 4G UE
        ue4g = Ue4gNode(
            imsi=imsi,
            k=k,
            opc=opc,
            sqn=32,
            pci=1,
            air_port=air_port,
            trace_callback=_on_trace,
            local_clock=clock,
        )
        ue4g.connect_air()

        # Give AirClient connections a moment to register in AirProcess
        await asyncio.sleep(0.2)

        # 6. Initiate Attach procedure
        await ue4g.start_attach()

        # 7. Advance time and wait for Attach + Security Activation
        for _ in range(60):
            if ue4g.security_active and mme.ue_contexts.get(1, {}).get("security_active"):
                break
            await asyncio.sleep(0.05)
            clock.advance_by(10)

        assert ue4g.security_active is True, f"UE failed to activate security, state={ue4g.state}, error={ue4g.last_error}"
        assert ue4g.state == "ATTACHED"
        assert mme.ue_contexts[1]["security_active"] is True
        assert mme.ue_contexts[1]["state"] == "SECURITY_ACTIVE"

        # 8. Clean up all nodes
        ue4g.stop()
        await enb.stop()
        await mme.stop()
        await hss.stop()
        air_proc.stop()
        writer.close()

        # 9. Validate wire packets using tshark
        if not os.path.exists(TSHARK):
            pytest.skip(f"tshark not found at {TSHARK}")

        res = subprocess.run(
            [TSHARK, "-r", pcapng_path, "-Y", "s1ap or diameter", "-V"],
            capture_output=True,
            text=True,
        )
        assert res.returncode == 0, f"tshark failed: {res.stderr}"
        stdout = res.stdout

        # Verify S1AP messages on the wire
        assert "InitialUEMessage" in stdout or "procedureCode: 12" in stdout
        assert "DownlinkNASTransport" in stdout or "procedureCode: 11" in stdout
        assert "UplinkNASTransport" in stdout or "procedureCode: 13" in stdout

        # Verify Diameter S6a messages on the wire
        assert "Authentication-Information" in stdout or "Command Code: 318" in stdout

        # Verify 0 malformed packets
        assert "malformed" not in stdout.lower()
        assert "expert info" not in stdout.lower() or "error" not in stdout.lower()

    asyncio.run(asyncio.wait_for(_test(), timeout=15.0))
