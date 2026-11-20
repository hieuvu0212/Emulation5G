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

        air_proc = None
        hss = None
        mme = None
        enb = None
        ue4g = None

        try:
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

        finally:
            # Clean up all nodes reliably
            if ue4g:
                ue4g.stop()
            if enb:
                await enb.stop()
            if mme:
                await mme.stop()
            if hss:
                await hss.stop()
            if air_proc:
                air_proc.stop()
            writer.close()

        return pcapng_path

    pcapng_path = asyncio.run(asyncio.wait_for(_test(), timeout=15.0))

    # 8. Validate wire packets using tshark
    assert os.path.exists(TSHARK), f"tshark not found at {TSHARK}"
    assert os.path.exists(pcapng_path), f"PCAPNG not found at {pcapng_path}"

    # Verify zero malformed packets
    r_mal = subprocess.run([TSHARK, "-n", "-r", pcapng_path, "-Y", "_ws.malformed"], capture_output=True, text=True)
    assert not r_mal.stdout.strip(), f"Found malformed packets in tshark: {r_mal.stdout}"

    # Verify strict S1AP procedureCodes on wire (12: InitialUEMessage, 11: DownlinkNASTransport, 13: UplinkNASTransport)
    r_s1ap = subprocess.run(
        [TSHARK, "-n", "-r", pcapng_path, "-Y", "s1ap", "-T", "fields", "-e", "s1ap.procedureCode"],
        capture_output=True,
        text=True,
    )
    assert r_s1ap.returncode == 0
    s1ap_proc_codes = [line.strip() for line in r_s1ap.stdout.strip().splitlines() if line.strip()]
    assert "12" in s1ap_proc_codes, f"InitialUEMessage (procedureCode 12) must be present in S1AP, got: {s1ap_proc_codes}"
    assert "11" in s1ap_proc_codes, f"DownlinkNASTransport (procedureCode 11) must be present in S1AP, got: {s1ap_proc_codes}"
    assert "13" in s1ap_proc_codes, f"UplinkNASTransport (procedureCode 13) must be present in S1AP, got: {s1ap_proc_codes}"

    # Verify strict Diameter command codes (318 for 3GPP-Authentication-Information AIR & AIA)
    r_diam = subprocess.run(
        [TSHARK, "-n", "-r", pcapng_path, "-Y", "diameter", "-T", "fields", "-e", "diameter.cmd.code"],
        capture_output=True,
        text=True,
    )
    assert r_diam.returncode == 0
    diam_cmd_codes = [line.strip() for line in r_diam.stdout.strip().splitlines() if line.strip()]
    assert "318" in diam_cmd_codes, f"Diameter AIR/AIA (cmd.code 318) must be present, got: {diam_cmd_codes}"
    assert len(diam_cmd_codes) >= 2, f"Expected at least 2 Diameter messages (AIR and AIA), got: {diam_cmd_codes}"

    # Verify wire frame descriptions and protocol dissection summary
    r_summary = subprocess.run(
        [TSHARK, "-n", "-r", pcapng_path, "-Y", "s1ap or diameter", "-T", "fields", "-e", "frame.number", "-e", "_ws.col.Protocol", "-e", "_ws.col.Info"],
        capture_output=True,
        text=True,
    )
    assert r_summary.returncode == 0
    summary_lines = r_summary.stdout.strip().splitlines()
    assert len(summary_lines) >= 7, f"Expected at least 7 wire packets, got: {r_summary.stdout}"
    assert any("InitialUEMessage" in line for line in summary_lines)
    assert any("Authentication-Information Request" in line or "318" in line for line in summary_lines)
    assert any("Authentication-Information Answer" in line or "318" in line for line in summary_lines)
    assert any("DownlinkNASTransport" in line for line in summary_lines)
    assert any("UplinkNASTransport" in line for line in summary_lines)
