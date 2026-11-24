"""Task 5 (Story 9 Redo): Real Stack Interactive Map, Real Node Handover, Trace Collector Inspector, and Playwright Verification.

Strict Compliance (Review 40/41/43):
1. No pre-baked scenarios (run_walking_handover_scenario deleted).
2. No pre-written fake events or hardcoded hex strings.
3. No synthetic pixel-painted screenshots.
4. No mock_events.
5. Real 5GS socket stack: UDM, AUSF, AMF over HTTP/NGAP TCP; 2 real gNBs sharing AirProcess;
   real UE with USIM; Event A3 measurement report; real Xn Handover.
6. Test does NOT start nodes or call ue_rrc.start_connection directly: 2 gNBs and 1 UE are added
   via REST API (/api/world/cells, /api/world/ues), and EmuWebApp starts/links/connects all nodes.
7. Periodic GnbBroadcaster used throughout: no manual test BROADCAST messages sent.
8. Real map interaction: Dragging UE sends update_ue_position over WebSocket to app world & AirProcess.
9. Inspector reads trace collector: Entire hex dump matches collector event byte-for-byte.
10. Real browser capture: Playwright opens web dashboard and captures real UI screenshot >= 20 KB.
11. Tshark individual wire assertions for each handover message (strictly NO "or").
"""

import asyncio
import json
import os
import socket
import subprocess
from typing import Any, Dict, List, Optional
import aiohttp
from playwright.async_api import async_playwright

from emu5g.amf.n2 import AMF_DEFAULT_IP, AMF_DEFAULT_PORT, AmfN2Server
from emu5g.ausf.ue_auth import AUSF_DEFAULT_IP, AUSF_DEFAULT_PORT, AusfServer
from emu5g.collector.pcapng import PcapNGWriter
from emu5g.common.simclock import LocalClock
from emu5g.radio.air import AirProcess
from emu5g.udm.ueau import UDM_DEFAULT_IP, UDM_DEFAULT_PORT, UdmServer
from emu5g.web.app import EmuWebApp

TSHARK = os.environ.get("TSHARK", r"D:\Tools\Wireshark\tshark.exe")
CHROME_PATH = r"C:\Program Files\Google\Chrome\Application\chrome.exe"


def get_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.100", 0))
        return s.getsockname()[1]


def test_story9_e2e_real_interactive_map_handover(tmp_path):
    """End-to-end integration test: add 2 gNBs + 1 UE via REST API, EmuWebApp starts/connects real nodes, dragging UE triggers real handover, inspector verified with tshark, Playwright screenshot."""
    async def _test():
        clock = LocalClock()
        pcapng_path = str(tmp_path / "story9_handover.pcapng")
        writer = PcapNGWriter(pcapng_path)
        app: Optional[EmuWebApp] = None

        # 1. Allocate ports
        web_port = get_free_port()
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            air_port = s.getsockname()[1]

        # 2. Start Core NFs (UDM, AUSF, AMF)
        def _on_amf_trace(event: Dict[str, Any]) -> None:
            writer.write_event(event)
            if app:
                app.add_event(event)

        udm = UdmServer(host=UDM_DEFAULT_IP, port=UDM_DEFAULT_PORT, subscribers_path="data/subscribers.yaml")
        await udm.start()

        ausf = AusfServer(host=AUSF_DEFAULT_IP, port=AUSF_DEFAULT_PORT, udm_url=f"http://{UDM_DEFAULT_IP}:{UDM_DEFAULT_PORT}")
        await ausf.start()

        amf = AmfN2Server(
            ip=AMF_DEFAULT_IP,
            port=AMF_DEFAULT_PORT,
            clock=clock,
            ausf_url=f"http://{AUSF_DEFAULT_IP}:{AUSF_DEFAULT_PORT}",
            trace_callback=_on_amf_trace,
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
        air_proc = AirProcess(host="127.0.0.1", port=air_port, clock=clock, config=air_config)
        air_proc.start()

        # 4. Start Web Dashboard with built-in live node lifecycle management
        app = EmuWebApp(
            host="127.0.0.100",
            port=web_port,
            enable_live_nodes=True,
            air_host="127.0.0.1",
            air_port=air_port,
            amf_ip=AMF_DEFAULT_IP,
            amf_port=AMF_DEFAULT_PORT,
            clock=clock,
            trace_callback=writer.write_event,
            init_default_cells=False,
        )
        app.start()

        headers = {"Origin": f"http://127.0.0.100:{web_port}"}
        session = aiohttp.ClientSession()

        try:
            # 5. Add 2 gNBs and 1 UE via REST API (EmuWebApp starts and connects real nodes automatically)
            async with session.post(
                f"http://127.0.0.100:{web_port}/api/world/cells",
                headers=headers,
                json={"id": "gnb1", "pci": 1, "band": "n41", "pos": [0.0, 0.0], "tx_power_dbm": 43.0, "cell_type": "gnb"},
            ) as resp:
                assert resp.status == 201

            async with session.post(
                f"http://127.0.0.100:{web_port}/api/world/cells",
                headers=headers,
                json={"id": "gnb2", "pci": 2, "band": "n41", "pos": [200.0, 0.0], "tx_power_dbm": 43.0, "cell_type": "gnb"},
            ) as resp:
                assert resp.status == 201

            async with session.post(
                f"http://127.0.0.100:{web_port}/api/world/ues",
                headers=headers,
                json={"id": "ue1", "supi": "imsi-001010000000001", "pos": [10.0, 0.0]},
            ) as resp:
                assert resp.status == 201

            # 6. Connect WebSocket client to web dashboard
            ws = await session.ws_connect(f"http://127.0.0.100:{web_port}/ws", headers=headers)
            ws_received_events: List[Dict[str, Any]] = []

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

            # 7. Wait for UE to autonomously complete Initial Registration to gNB1
            for _ in range(200):
                ue_dict = app.world.ues["ue1"].to_dict()
                if ue_dict["state"] == "RRC_CONNECTED" and ue_dict["fgmm_state"] == "5GMM-REGISTERED":
                    break
                await asyncio.sleep(0.02)
                clock.advance_by(10)

            async with session.get(f"http://127.0.0.100:{web_port}/api/world", headers=headers) as resp:
                assert resp.status == 200
                world_state = await resp.json()
            ue_world = next((u for u in world_state["ues"] if u["id"] == "ue1"), None)
            assert ue_world is not None
            assert ue_world["state"] == "RRC_CONNECTED", f"UE must be RRC_CONNECTED: {ue_world}"
            assert ue_world["fgmm_state"] == "5GMM-REGISTERED", f"UE must be 5GMM-REGISTERED: {ue_world}"
            assert ue_world["serving_cell"] == 1, f"UE must initially serve on PCI=1: {ue_world}"

            # 8. Drag UE towards gNB2 via WebSocket action (moving from 10m to 190m)
            # Periodic GnbBroadcaster is running: NO test manual BROADCAST messages sent
            await ws.send_str(json.dumps({
                "action": "update_ue_position",
                "ue_id": "ue1",
                "pos": [190.0, 0.0],
            }))
            await asyncio.sleep(0.05)

            # 9. Advance virtual clock; GnbBroadcasters periodically broadcast MIB/SIB1
            # UE detects serving RSRP < neighbor RSRP, enters Event A3 condition, transmits MeasurementReport,
            # gNB1 initiates Xn Handover to gNB2.
            for _ in range(120):
                if app.world.ues["ue1"].to_dict()["serving_cell"] == 2:
                    break
                clock.advance_by(20)
                await asyncio.sleep(0.02)

            # Verify world UE entity reflects real running node state after handover
            ue_entity = app.world.ues.get("ue1")
            assert ue_entity is not None
            ue_dict = ue_entity.to_dict()
            assert ue_dict["state"] == "RRC_CONNECTED", f"World state must match real UE: {ue_dict}"
            assert ue_dict["fgmm_state"] == "5GMM-REGISTERED", f"World fgmm_state must match real UE: {ue_dict}"
            assert ue_dict["serving_cell"] == 2, f"UE must have completed real handover to gNB2 (PCI=2): {ue_dict}"

            # 10. Allow events to flush to WebSocket
            await asyncio.sleep(0.1)

            # 11. Verify Inspector Trace Collector events via REST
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

            # 12. Check deep inspection on HandoverRequest event: Full hex dump byte-for-byte match
            ho_ev = next(e for e in app.events if e.get("name") == "HandoverRequest")
            ho_seq = ho_ev["seq"]
            async with session.get(f"http://127.0.0.100:{web_port}/api/events/{ho_seq}/inspect", headers=headers) as resp:
                assert resp.status == 200
                inspect_info = await resp.json()
                assert "0000  " in inspect_info["hex_dump"]
                assert "HandoverRequest" in str(inspect_info["decode_tree"])
                # Compare full event raw_hex byte-for-byte against formatted hex dump
                ho_raw_hex = ho_ev["raw_hex"].lower()
                dump_hex = "".join(
                    line.split("|")[0][6:].replace(" ", "")
                    for line in inspect_info["hex_dump"].splitlines()
                    if "|" in line
                ).lower()
                assert dump_hex == ho_raw_hex, "Full HandoverRequest raw hex must match inspector hex dump byte-for-byte"

            # 13. Real browser screenshot with Playwright written strictly to tmp_path (do not touch docs/)
            screenshot_path = tmp_path / "story9_map_inspector.png"
            async with async_playwright() as p:
                browser = await p.chromium.launch(executable_path=CHROME_PATH, headless=True)
                page = await browser.new_page(viewport={"width": 1280, "height": 800})
                await page.goto(f"http://127.0.0.100:{web_port}/", wait_until="domcontentloaded")
                await page.wait_for_timeout(500)
                await page.screenshot(path=str(screenshot_path))
                await browser.close()

            assert screenshot_path.exists()
            assert screenshot_path.stat().st_size >= 20000, "Playwright screenshot must be >= 20 KB"

            ws_task.cancel()
            await ws.close()
            await session.close()

        finally:
            if app is not None:
                app.stop()
            air_proc.stop()
            await amf.stop()
            await ausf.stop()
            await udm.stop()
            clock.close()
            writer.close()
            await asyncio.sleep(0.05)

        # 14. Verify with tshark: strictly check individual messages without "or"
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
        assert ho_raw_hex in pcap_hex_clean, "Collector pcap must match inspector hex byte-for-byte"

        # Message 1: MeasurementReport (NR-RRC)
        mr_out = subprocess.check_output(
            [TSHARK, "-r", pcapng_path, "-Y", "nr-rrc.measurementReport_element"],
            text=True,
        )
        assert len(mr_out.strip()) > 0, "Collector pcap must record wire MeasurementReport"
        assert "measurementReport" in mr_out or "Measurement Report" in mr_out

        # Message 2: HandoverRequest (XnAP)
        ho_req_out = subprocess.check_output(
            [TSHARK, "-r", pcapng_path, "-Y", "xnap.HandoverRequest_element"],
            text=True,
        )
        assert len(ho_req_out.strip()) > 0, "Collector pcap must record wire XnAP HandoverRequest"
        assert "HandoverRequest" in ho_req_out

        # Message 3: HandoverRequestAcknowledge (XnAP)
        ho_ack_out = subprocess.check_output(
            [TSHARK, "-r", pcapng_path, "-Y", "xnap.HandoverRequestAcknowledge_element"],
            text=True,
        )
        assert len(ho_ack_out.strip()) > 0, "Collector pcap must record wire XnAP HandoverRequestAcknowledge"
        assert "HandoverRequestAcknowledge" in ho_ack_out

        # Message 4: RRCReconfiguration (NR-RRC)
        rec_out = subprocess.check_output(
            [TSHARK, "-r", pcapng_path, "-Y", "nr-rrc.rrcReconfiguration_element"],
            text=True,
        )
        assert len(rec_out.strip()) > 0, "Collector pcap must record wire RRCReconfiguration"
        assert "rrcReconfiguration" in rec_out or "RRC Reconfiguration" in rec_out

        # Message 5: RRCReconfigurationComplete (NR-RRC)
        comp_out = subprocess.check_output(
            [TSHARK, "-r", pcapng_path, "-Y", "nr-rrc.rrcReconfigurationComplete_element"],
            text=True,
        )
        assert len(comp_out.strip()) > 0, "Collector pcap must record wire RRCReconfigurationComplete"
        assert "rrcReconfigurationComplete" in comp_out or "RRC Reconfiguration Complete" in comp_out

        # Message 6: PathSwitchRequest (NGAP)
        ps_req_out = subprocess.check_output(
            [TSHARK, "-r", pcapng_path, "-Y", "ngap.PathSwitchRequest_element"],
            text=True,
        )
        assert len(ps_req_out.strip()) > 0, "Collector pcap must record wire NGAP PathSwitchRequest"
        assert "PathSwitchRequest" in ps_req_out

        # Message 7: PathSwitchRequestAcknowledge (NGAP)
        ps_ack_out = subprocess.check_output(
            [TSHARK, "-r", pcapng_path, "-Y", "ngap.PathSwitchRequestAcknowledge_element"],
            text=True,
        )
        assert len(ps_ack_out.strip()) > 0, "Collector pcap must record wire NGAP PathSwitchRequestAcknowledge"
        assert "PathSwitchRequestAcknowledge" in ps_ack_out

        # Message 8: UEContextRelease (XnAP)
        rel_out = subprocess.check_output(
            [TSHARK, "-r", pcapng_path, "-Y", "xnap.UEContextRelease_element"],
            text=True,
        )
        assert len(rel_out.strip()) > 0, "Collector pcap must record wire XnAP UEContextRelease"
        assert "UEContextRelease" in rel_out

        # Message 9: 0 malformed frames
        malformed_out = subprocess.check_output(
            [TSHARK, "-r", pcapng_path, "-Y", "_ws.malformed"],
            text=True,
        )
        assert len(malformed_out.strip()) == 0, f"Pcap must contain 0 malformed frames: {malformed_out}"

    asyncio.run(asyncio.wait_for(_test(), timeout=30.0))
