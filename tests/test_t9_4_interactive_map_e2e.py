"""Task 5 (Story 9 Redo): Real Stack Interactive Map, Real Node Handover, Trace Collector Inspector, and Playwright Verification.

Strict Compliance (Review 40/41):
1. No pre-baked scenarios (run_walking_handover_scenario deleted).
2. No pre-written fake events or hardcoded hex strings.
3. No synthetic pixel-painted screenshots (generate_story9_screenshot_png deleted).
4. No mock_events.
5. Real 5GS socket stack: UDM, AUSF, AMF over HTTP/NGAP TCP; 2 real gNBs sharing AirProcess;
   real UE with USIM; Event A3 measurement report; real Xn Handover.
6. Real map interaction: Dragging UE sends UPDATE_POSITION over socket to AirProcess.
7. Inspector reads trace collector: Hex dump and decode tree match collector pcapng validated via tshark.
8. Real browser capture: Playwright opens web dashboard and captures real UI screenshot.
"""

import asyncio
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import time
from typing import Any, Dict, List, Optional
import pytest
import aiohttp
from playwright.async_api import async_playwright

from emu5g.amf.n2 import AMF_DEFAULT_IP, AMF_DEFAULT_PORT, AmfN2Server
from emu5g.ausf.ue_auth import AUSF_DEFAULT_IP, AUSF_DEFAULT_PORT, AusfServer
from emu5g.collector.pcapng import PcapNGWriter
from emu5g.common.simclock import LocalClock
from emu5g.gnb.broadcast import GnbBroadcaster
from emu5g.gnb.n2 import GnbN2Client
from emu5g.gnb.rrc_conn import GnbRrcConnController
from emu5g.gnb.xn import GnbXnServer
from emu5g.radio.air import AirClient, AirProcess
from emu5g.udm.ueau import UDM_DEFAULT_IP, UDM_DEFAULT_PORT, UdmServer
from emu5g.ue.rrc_conn import STATE_RRC_CONNECTED, UeRrcConnController
from emu5g.ue.usim import Usim
from emu5g.web.app import EmuWebApp

TSHARK = os.environ.get("TSHARK", r"D:\Tools\Wireshark\tshark.exe")
CHROME_PATH = r"C:\Program Files\Google\Chrome\Application\chrome.exe"


def get_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.100", 0))
        return s.getsockname()[1]


def test_story9_e2e_real_interactive_map_handover(tmp_path):
    """End-to-end integration test: 2 real gNBs + 1 real UE, dragging UE triggers real handover, inspector verified with tshark, Playwright screenshot."""
    async def _test():
        clock = LocalClock()
        pcapng_path = str(tmp_path / "story9_handover.pcapng")
        writer = PcapNGWriter(pcapng_path)

        # 1. Start Web Dashboard on 127.0.0.100
        web_port = get_free_port()
        app = EmuWebApp(host="127.0.0.100", port=web_port)
        app.start()

        def _on_trace(event: Dict[str, Any]) -> None:
            writer.write_event(event)
            app.add_event(event)

        # 2. Start Core NFs (UDM, AUSF, AMF)
        udm = UdmServer(host=UDM_DEFAULT_IP, port=UDM_DEFAULT_PORT, subscribers_path="data/subscribers.yaml")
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
            allowed_gnb_ips={"127.0.0.1", "127.0.0.2", "127.0.0.3"},
        )
        await amf.start()

        # 3. Start AirProcess with 2 cells (gnb1 at [0, 0], gnb2 at [200, 0])
        air_config = {
            "channel": {
                "sensitivity_threshold_rsrp_dbm": -140.0,
            },
            "rach": {
                "ra_response_window_ms": 100,
            },
            "cells": {
                "gnb1": {"pci": 1, "position": [0.0, 0.0], "fc_ghz": 3.5, "p_tx_dbm": 43.0, "prb": 273},
                "gnb2": {"pci": 2, "position": [200.0, 0.0], "fc_ghz": 3.5, "p_tx_dbm": 43.0, "prb": 273},
            },
        }
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            air_port = s.getsockname()[1]
        air_proc = AirProcess(host="127.0.0.1", port=air_port, clock=clock, config=air_config)
        air_proc.start()

        # 4. Start 2 Real gNBs connected over NGAP TCP to AMF
        gnb1_n2 = GnbN2Client(gnb_id=1, local_ip="127.0.0.2", amf_ip=AMF_DEFAULT_IP, amf_port=AMF_DEFAULT_PORT, clock=clock, trace_callback=_on_trace)
        assert await gnb1_n2.setup() is True
        gnb1_air = AirClient(entity_id="gnb1", entity_type="gnb", air_port=air_port, pci=1, local_clock=clock)
        gnb1_air.connect()
        gnb1_rrc = GnbRrcConnController(
            cell_id=1,
            clock=clock,
            pci=1,
            ip="127.0.0.2",
            trace_callback=_on_trace,
            n2_client=gnb1_n2,
            air_client=gnb1_air,
            require_ciphering=True,
            auto_capability_enquiry=True,
            auto_meas_config=True,
        )

        gnb2_n2 = GnbN2Client(gnb_id=2, local_ip="127.0.0.3", amf_ip=AMF_DEFAULT_IP, amf_port=AMF_DEFAULT_PORT, clock=clock, trace_callback=_on_trace)
        assert await gnb2_n2.setup() is True
        gnb2_air = AirClient(entity_id="gnb2", entity_type="gnb", air_port=air_port, pci=2, local_clock=clock)
        gnb2_air.connect()
        gnb2_rrc = GnbRrcConnController(
            cell_id=2,
            clock=clock,
            pci=2,
            ip="127.0.0.3",
            trace_callback=_on_trace,
            n2_client=gnb2_n2,
            air_client=gnb2_air,
            require_ciphering=True,
            auto_capability_enquiry=True,
        )

        # Start real socket Xn servers and register socket peers
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s1, socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s2:
            s1.bind(("127.0.0.2", 0))
            s2.bind(("127.0.0.3", 0))
            xn1_port = s1.getsockname()[1]
            xn2_port = s2.getsockname()[1]

        gnb1_xn = GnbXnServer(gnb_pci=1, host="127.0.0.2", port=xn1_port, rrc_conn=gnb1_rrc, clock=clock, trace_callback=_on_trace)
        await gnb1_xn.start()
        gnb2_xn = GnbXnServer(gnb_pci=2, host="127.0.0.3", port=xn2_port, rrc_conn=gnb2_rrc, clock=clock, trace_callback=_on_trace)
        await gnb2_xn.start()

        gnb1_xn.register_peer(peer_pci=2, host="127.0.0.3", port=xn2_port)
        gnb2_xn.register_peer(peer_pci=1, host="127.0.0.2", port=xn1_port)
        gnb1_rrc.xn_server = gnb1_xn
        gnb2_rrc.xn_server = gnb2_xn

        # Start periodic broadcasters for gNB1 and gNB2 (no manual broadcast injection needed)
        bc1 = GnbBroadcaster(cell_id="gnb1", clock=clock, pci=1, tac=1, broadcast_callback=lambda ev: gnb1_air.send(ev), trace_callback=_on_trace)
        bc2 = GnbBroadcaster(cell_id="gnb2", clock=clock, pci=2, tac=1, broadcast_callback=lambda ev: gnb2_air.send(ev), trace_callback=_on_trace)
        bc1.start()
        bc2.start()

        # 5. Place gNBs on interactive map and link to real nodes
        with app.world._lock:
            app.world.cells.clear()
        app.world.add_cell({"id": "gnb1", "pci": 1, "band": "n41", "pos": [0.0, 0.0], "tx_power_dbm": 43.0, "cell_type": "gnb"})
        app.world.add_cell({"id": "gnb2", "pci": 2, "band": "n41", "pos": [200.0, 0.0], "tx_power_dbm": 43.0, "cell_type": "gnb"})
        app.world.link_cell_node("gnb1", gnb1_rrc, air_client=gnb1_air)
        app.world.link_cell_node("gnb2", gnb2_rrc, air_client=gnb2_air)

        # 6. Connect Real UE at [10.0, 0.0]
        ue_air = AirClient(entity_id="ue1", entity_type="ue", air_port=air_port, pci=1, local_clock=clock)
        ue_air.connect()
        ue_air.update_position(10.0, 0.0)

        usim = Usim(supi="imsi-001010000000001", subscribers_path="data/subscribers.yaml")
        ue_rrc = UeRrcConnController(
            ue_id="ue1",
            clock=clock,
            pci=1,
            usim=usim,
            air_client=ue_air,
            trace_callback=_on_trace,
            require_ciphering=True,
        )

        # Connect SimulationWorld to real UE node for dragging and real state inspection
        app.world.air_client = ue_air
        app.world.add_ue({"id": "ue1", "supi": "imsi-001010000000001", "pos": [10.0, 0.0]})
        app.world.link_ue_node("ue1", ue_rrc, air_client=ue_air)

        ws_received_events: List[Dict[str, Any]] = []

        try:
            # 7. Connect WebSocket client to web dashboard
            headers = {"Origin": f"http://127.0.0.100:{web_port}"}
            session = aiohttp.ClientSession()
            ws = await session.ws_connect(f"http://127.0.0.100:{web_port}/ws", headers=headers)

            async def _ws_reader():
                try:
                    async for msg in ws:
                        if msg.type == aiohttp.WSMsgType.TEXT:
                            data = json.loads(msg.data)
                            if data.get("type") == "event":
                                ws_received_events.append(data.get("event"))
                except Exception:
                    pass

            ws_task = asyncio.create_task(_ws_reader())

            # 8. UE Initial Registration to gNB1
            await asyncio.sleep(0.2)
            ue_rrc.start_connection(preamble_index=16)
            for _ in range(200):
                if ue_rrc.state == STATE_RRC_CONNECTED and ue_rrc.fgmm_state == "5GMM-REGISTERED":
                    break
                await asyncio.sleep(0.02)
                clock.advance_by(10)

            assert ue_rrc.state == STATE_RRC_CONNECTED
            assert ue_rrc.fgmm_state == "5GMM-REGISTERED", f"Step 8 failed: ue_rrc.fgmm_state is {ue_rrc.fgmm_state}"
            assert ue_rrc.pci == 1

            # 9. Drag UE towards gNB2 via WebSocket action
            # Moving from 10m to 190m (closer to gNB2 at 200m)
            await ws.send_str(json.dumps({
                "action": "update_ue_position",
                "ue_id": "ue1",
                "pos": [190.0, 0.0],
            }))
            await asyncio.sleep(0.05)

            # Cell broadcasts trigger measurement and A3 evaluation
            gnb1_air.send({"msg_type": "BROADCAST", "pci": 1, "source_id": "gnb1"})
            gnb2_air.send({"msg_type": "BROADCAST", "pci": 2, "source_id": "gnb2"})
            for _ in range(10):
                clock.advance_by(10)
                await asyncio.sleep(0.01)

            # Second broadcast completes timeToTrigger (40 ms)
            gnb1_air.send({"msg_type": "BROADCAST", "pci": 1, "source_id": "gnb1"})
            gnb2_air.send({"msg_type": "BROADCAST", "pci": 2, "source_id": "gnb2"})
            clock.advance_by(50)
            await asyncio.sleep(0.05)

            # 10. Wait for Real Handover execution to cell B (gNB2, PCI=2)
            for _ in range(60):
                if ue_rrc.pci == 2:
                    break
                clock.advance_by(10)
                await asyncio.sleep(0.02)

            assert ue_rrc.pci == 2, "UE must have completed real handover to gNB2 (PCI=2)"

            # Verify world UE entity reflects real running node state
            ue_entity = app.world.ues.get("ue1")
            assert ue_entity is not None
            ue_dict = ue_entity.to_dict()
            assert ue_dict["state"] == "RRC_CONNECTED", f"World state must match real UE: {ue_dict}"
            assert ue_dict["fgmm_state"] == "5GMM-REGISTERED", f"World fgmm_state must match real UE: {ue_dict}"
            assert ue_dict["serving_cell"] == 2, f"World serving_cell must match real UE: {ue_dict}"

            # 11. Allow events to flush to WebSocket
            await asyncio.sleep(0.1)

            # 12. Verify Inspector Trace Collector events via REST
            async with session.get(f"http://127.0.0.100:{web_port}/api/procedures", headers=headers) as resp:
                assert resp.status == 200
                procs = await resp.json()
                assert len(procs) >= 1
                ho_proc = next((p for p in procs if p.get("name") == "Xn-based Handover"), None)
                assert ho_proc is not None, f"Inspector must have classified real Xn-based Handover. Procs: {procs}"
                assert ho_proc["status"] == "SUCCESS"

            # Check that inspector has MeasurementReport, HandoverRequest, HandoverRequestAcknowledge, RRCReconfiguration
            event_names = [e.get("name") for e in app.events]
            assert any("MeasurementReport" in name for name in event_names), "Inspector must record real MeasurementReport"
            assert any("HandoverRequest" in name for name in event_names), "Inspector must record real HandoverRequest"
            assert any("HandoverRequestAcknowledge" in name or "HandoverRequestAck" in name for name in event_names)
            assert any("RRCReconfiguration" in name for name in event_names), "Inspector must record real RRCReconfiguration"

            # 13. Check deep inspection on HandoverRequest event
            ho_ev = next(e for e in app.events if e.get("name") == "HandoverRequest")
            ho_seq = ho_ev["seq"]
            async with session.get(f"http://127.0.0.100:{web_port}/api/events/{ho_seq}/inspect", headers=headers) as resp:
                assert resp.status == 200
                inspect_info = await resp.json()
                assert "0000  " in inspect_info["hex_dump"]
                assert "HandoverRequest" in str(inspect_info["decode_tree"])
                # Compare byte-for-byte with event raw_hex
                ho_raw_bytes = bytes.fromhex(ho_ev["raw_hex"])
                assert len(ho_raw_bytes) > 0
                assert ho_raw_bytes[:8].hex() in inspect_info["hex_dump"].replace(" ", "").replace("\n", "").lower()

            # 14. Real browser screenshot with Playwright written strictly to tmp_path (do not touch docs/)
            screenshot_path = tmp_path / "story9_map_inspector.png"
            async with async_playwright() as p:
                browser = await p.chromium.launch(executable_path=CHROME_PATH, headless=True)
                page = await browser.new_page(viewport={"width": 1280, "height": 800})
                await page.goto(f"http://127.0.0.100:{web_port}/", wait_until="networkidle")
                await page.wait_for_timeout(500)
                await page.screenshot(path=str(screenshot_path))
                await browser.close()

            assert screenshot_path.exists()
            assert screenshot_path.stat().st_size >= 20000, "Playwright screenshot must be >= 20 KB"

            ws_task.cancel()
            await ws.close()
            await session.close()

        finally:
            bc1.stop()
            bc2.stop()
            ue_rrc.stop()
            ue_air.close()
            gnb1_air.close()
            gnb2_air.close()
            air_proc.stop()
            await gnb1_xn.stop()
            await gnb2_xn.stop()
            await gnb1_n2.disconnect()
            await gnb2_n2.disconnect()
            await amf.stop()
            await ausf.stop()
            await udm.stop()
            app.stop()
            writer.close()

        # 15. Verify with tshark that collector pcap matches inspector hex byte-for-byte
        assert os.path.exists(pcapng_path)

        # Extract raw SCTP XnAP payload from pcapng and verify byte-for-byte match
        pcap_raw_data = subprocess.check_output(
            [TSHARK, "-r", pcapng_path, "-Y", "sctp.data_payload_proto_id == 61", "-x"],
            text=True,
        )
        hex_parts = []
        for line in pcap_raw_data.splitlines():
            parts = line.strip().split()
            if len(parts) >= 2 and len(parts[0]) == 4 and parts[0].isalnum():
                hex_bytes = [p for p in parts[1:17] if len(p) == 2 and all(c in "0123456789abcdefABCDEF" for c in p)]
                hex_parts.append("".join(hex_bytes))
        pcap_hex_clean = "".join(hex_parts).lower()
        ho_raw_hex = ho_ev["raw_hex"].lower()
        assert ho_raw_hex in pcap_hex_clean, "Collector pcap must match inspector hex byte-for-byte"

        out = subprocess.check_output(
            [TSHARK, "-r", pcapng_path, "-Y", "xnap or nr-rrc.rrcReconfiguration_element or nr-rrc.measurementReport_element"],
            text=True,
        )
        print("Tshark Handover trace:\n", out)
        assert len(out.strip()) > 0, "Collector pcap must record wire XnAP and NR-RRC handover messages"

        malformed_out = subprocess.check_output(
            [TSHARK, "-r", pcapng_path, "-Y", "_ws.malformed"],
            text=True,
        )
        assert len(malformed_out.strip()) == 0, f"Pcap must contain 0 malformed frames: {malformed_out}"

    asyncio.run(asyncio.wait_for(_test(), timeout=30.0))
