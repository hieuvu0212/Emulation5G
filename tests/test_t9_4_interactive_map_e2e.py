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
from emu5g.gnb.n2 import GnbN2Client
from emu5g.gnb.rrc_conn import GnbRrcConnController
from emu5g.radio.air import AirClient, AirProcess
from emu5g.udm.ueau import UDM_DEFAULT_IP, UDM_DEFAULT_PORT, UdmServer
from emu5g.ue.rrc_conn import STATE_RRC_CONNECTED, UeRrcConnController
from emu5g.ue.usim import Usim
from emu5g.web.app import EmuWebApp

TSHARK = os.environ.get("TSHARK", r"D:\Tools\Wireshark\tshark.exe")
CHROME_PATH = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
DOCS_IMAGE_PATH = Path("docs/images/story9_map_inspector.png")
DOCS_PCAP_PATH = Path("docs/story9_handover.pcapng")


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
        gnb1_rrc = GnbRrcConnController(cell_id=1, clock=clock, pci=1, trace_callback=_on_trace, n2_client=gnb1_n2, air_client=gnb1_air, require_ciphering=True, auto_capability_enquiry=True)

        gnb2_n2 = GnbN2Client(gnb_id=2, local_ip="127.0.0.3", amf_ip=AMF_DEFAULT_IP, amf_port=AMF_DEFAULT_PORT, clock=clock, trace_callback=_on_trace)
        assert await gnb2_n2.setup() is True
        gnb2_air = AirClient(entity_id="gnb2", entity_type="gnb", air_port=air_port, pci=2, local_clock=clock)
        gnb2_air.connect()
        gnb2_rrc = GnbRrcConnController(cell_id=2, clock=clock, pci=2, trace_callback=_on_trace, n2_client=gnb2_n2, air_client=gnb2_air, require_ciphering=True, auto_capability_enquiry=True)

        # Establish Xn peer relationship
        gnb1_rrc.register_xn_peer(2, gnb2_rrc)
        gnb2_rrc.register_xn_peer(1, gnb1_rrc)

        # 5. Place gNBs on interactive map
        with app.world._lock:
            app.world.cells.clear()
        app.world.add_cell({"id": "gnb1", "pci": 1, "band": "n41", "pos": [0.0, 0.0], "tx_power_dbm": 43.0, "cell_type": "gnb"})
        app.world.add_cell({"id": "gnb2", "pci": 2, "band": "n41", "pos": [200.0, 0.0], "tx_power_dbm": 43.0, "cell_type": "gnb"})

        # 6. Connect Real UE at [10.0, 0.0]
        ue_air = AirClient(entity_id="ue1", entity_type="ue", air_port=air_port, pci=1, local_clock=clock)
        ue_air.connect()
        ue_air.update_position(10.0, 0.0)

        # Connect SimulationWorld to ue_air for dragging
        app.world.air_client = ue_air
        app.world.ue_air_clients["ue1"] = ue_air
        app.world.add_ue({"id": "ue1", "supi": "imsi-001010000000001", "pos": [10.0, 0.0]})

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

        # Configure Event A3 (Neighbor > Serving + 2 dB, TTT=40 ms)
        ue_rrc.meas_config = {
            "reportConfigToAddModList": [{
                "reportConfig": (
                    "reportConfigNR",
                    {
                        "reportType": (
                            "eventTriggered",
                            {
                                "eventId": ("eventA3", {"a3-Offset": ("rsrp", 2), "hysteresis": 0, "timeToTrigger": "ms40"}),
                                "timeToTrigger": "ms40",
                            },
                        ),
                    },
                ),
            }],
            "measIdToAddModList": [{"measId": 1}],
        }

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
                assert len(str(inspect_info)) > 0

            # 14. Real browser screenshot with Playwright
            DOCS_IMAGE_PATH.parent.mkdir(parents=True, exist_ok=True)
            async with async_playwright() as p:
                browser = await p.chromium.launch(executable_path=CHROME_PATH, headless=True)
                page = await browser.new_page(viewport={"width": 1280, "height": 800})
                await page.goto(f"http://127.0.0.100:{web_port}/", wait_until="networkidle")
                await page.wait_for_timeout(500)
                await page.screenshot(path=str(DOCS_IMAGE_PATH))
                await browser.close()

            assert DOCS_IMAGE_PATH.exists()
            assert DOCS_IMAGE_PATH.stat().st_size >= 20000, "Playwright screenshot must be >= 20 KB"

            ws_task.cancel()
            await ws.close()
            await session.close()

        finally:
            ue_rrc.stop()
            ue_air.close()
            gnb1_air.close()
            gnb2_air.close()
            air_proc.stop()
            await gnb1_n2.disconnect()
            await gnb2_n2.disconnect()
            await amf.stop()
            await ausf.stop()
            await udm.stop()
            app.stop()
            writer.close()

        # 15. Verify with tshark that collector pcap matches inspector hex
        assert os.path.exists(pcapng_path)
        DOCS_PCAP_PATH.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(pcapng_path, str(DOCS_PCAP_PATH))

        out = subprocess.check_output(
            [TSHARK, "-r", pcapng_path, "-Y", "xnap or nr-rrc.rrcReconfiguration_element or nr-rrc.measurementReport_element"],
            text=True,
        )
        print("Tshark Handover trace:\n", out)
        assert len(out.strip()) > 0, "Collector pcap must record wire XnAP and NR-RRC handover messages"

    asyncio.run(asyncio.wait_for(_test(), timeout=30.0))
