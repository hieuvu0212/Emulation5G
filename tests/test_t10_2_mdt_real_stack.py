"""tests/test_t10_2_mdt_real_stack.py
E2E Integration Test: Autonomous 5G NR Immediate & Logged MDT (TS 37.320 / TS 38.331 R16)
on Spatial Map with EmuWebApp REST + WebSocket + Canvas UI over Real Sockets.

Verifies:
1. Real socket stack: AirProcess, Core NFs (UDM, AUSF, AMF), gNB (+GnbBroadcaster), UE, EmuWebApp.
2. Autonomous Immediate MDT in RRC_CONNECTED:
   - gNB with auto_mdt=True sends RRCReconfiguration (measConfig measId=2, isolated from handover)
   - GnbBroadcaster + AirProcess deliver real RSRP + UE position -> UE autonomously sends
     MeasurementReport (UPER NR RRC) with location coordinates (100, 200) -> World records mdt_type='immediate'.
   - Verified zero NGAP HandoverRequired (procedureCode == 12).
3. Autonomous Logged MDT in RRC_IDLE:
   - gNB sends LoggedMeasurementConfiguration (UPER NR RRC) automatically after RRCReconfigurationComplete.
   - gNB inactivity timer expires on LocalClock -> NGAP UEContextRelease -> RRCRelease -> RRC_IDLE.
   - UE moves across (120, 220), (150, 250), (180, 280) via update_position (AirProcess sync);
     UE loggingInterval virtual timer on LocalClock autonomously logs real Air RSRP + Air positions.
   - UE reconnects: RRCSetupRequest -> RRCSetup -> RRCSetupComplete(logMeasAvailable-r16, ServiceRequest)
     -> AMF InitialContextSetup -> SecurityModeCommand -> SecurityModeComplete
     -> gNB UEInformationRequest -> UEInformationResponse -> World records 3 logged MDT records.
4. EmuWebApp REST API + WebSocket + Playwright Canvas UI verification:
   - GET /api/world/mdt_logs returns 4+ MDT points.
   - Playwright browser receives live mdt_record via WebSocket, renders MDT RSRP layer on #sim-map-canvas,
     verifies #btn-mdt-toggle, and saves screenshot to tmp_path.
5. Wireshark / tshark verification:
   - Unconditional D:\\Tools\\Wireshark\\tshark.exe execution; _ws.malformed == 0.
   - Strictly ascending frame order including SecurityModeComplete < UEInformationRequest < UEInformationResponse.
"""

from __future__ import annotations

import asyncio
import os
import socket
import subprocess
from typing import Any, Dict, List, Optional

import aiohttp
import pytest
from playwright.sync_api import sync_playwright

from emu5g.amf.n2 import AmfN2Server
from emu5g.ausf.ue_auth import AusfServer
from tests.helpers import wait_until
from emu5g.collector.pcapng import PcapNGWriter
from emu5g.common.simclock import LocalClock
from emu5g.gnb.broadcast import GnbBroadcaster
from emu5g.gnb.n2 import GnbN2Client
from emu5g.gnb.rrc_conn import GnbRrcConnController
from emu5g.radio.air import AirClient, AirProcess
from emu5g.udm.ueau import UdmServer
from emu5g.ue.rrc_conn import STATE_RRC_CONNECTED, STATE_RRC_IDLE, UeRrcConnController
from emu5g.ue.usim import Usim
from emu5g.web.app import EmuWebApp
from emu5g.web.world import SimulationWorld

TSHARK = r"D:\Tools\Wireshark\tshark.exe"
CHROME_PATH = r"C:\Program Files\Google\Chrome\Application\chrome.exe"


def _free_port(host: str = "127.0.0.1") -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind((host, 0))
        return s.getsockname()[1]


def _tshark_query(pcap_path: str, display_filter: str) -> List[int]:
    """Run tshark query and return strictly ascending frame numbers matching filter."""
    cmd = [
        TSHARK,
        "--enable-heuristic",
        "mac_nr_udp",
        "--enable-heuristic",
        "mac_lte_udp",
        "-r",
        pcap_path,
        "-Y",
        display_filter,
        "-T",
        "fields",
        "-e",
        "frame.number",
    ]
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=True)
    frames: List[int] = []
    for line in res.stdout.strip().splitlines():
        line = line.strip()
        if line and line.isdigit():
            frames.append(int(line))
    return frames


def _tshark_check_zero_malformed(pcap_path: str) -> None:
    """Ensure zero malformed frames in pcapng trace."""
    frames = _tshark_query(pcap_path, "_ws.malformed")
    assert len(frames) == 0, f"Malformed frames found in {pcap_path}: {frames}"


def test_t10_2_mdt_real_stack(tmp_path) -> None:
    """E2E Test: Autonomous 5G NR Immediate & Logged MDT on Spatial Map over real sockets."""
    pcap_path = str(tmp_path / "t10_2_mdt_real_stack.pcapng")

    async def _run() -> None:
        clock = LocalClock()
        writer = PcapNGWriter(pcap_path)

        def _on_trace(event: Dict[str, Any]) -> None:
            writer.write_event(event)

        air_proc: Optional[AirProcess] = None
        udm: Optional[UdmServer] = None
        ausf: Optional[AusfServer] = None
        amf: Optional[AmfN2Server] = None
        gnb_n2: Optional[GnbN2Client] = None
        gnb_air: Optional[AirClient] = None
        gnb_rrc: Optional[GnbRrcConnController] = None
        gnb_bc: Optional[GnbBroadcaster] = None
        ue_air: Optional[AirClient] = None
        ue_rrc: Optional[UeRrcConnController] = None
        web_app: Optional[EmuWebApp] = None
        world: Optional[SimulationWorld] = None

        try:
            air_port = _free_port("127.0.0.1")
            air_proc = AirProcess(
                host="127.0.0.1",
                port=air_port,
                clock=clock,
                config={
                    "cells": {
                        "gnb1": {"pci": 1, "position": [0.0, 0.0], "p_tx_dbm": 46.0},
                    },
                    "rach": {"ra_response_window_ms": 100},
                },
            )
            air_proc.start()

            # 1. Start Core NFs (UDM, AUSF, AMF)
            udm_port = _free_port("127.0.0.9")
            ausf_port = _free_port("127.0.0.8")
            amf_port = _free_port("127.0.0.5")

            udm = UdmServer(host="127.0.0.9", port=udm_port, subscribers_path="data/subscribers.yaml")
            await udm.start()

            ausf = AusfServer(host="127.0.0.8", port=ausf_port, udm_url=f"http://127.0.0.9:{udm_port}")
            await ausf.start()

            amf = AmfN2Server(
                ip="127.0.0.5",
                port=amf_port,
                clock=clock,
                ausf_url=f"http://127.0.0.8:{ausf_port}",
                trace_callback=_on_trace,
                auto_smc=True,
                auto_ics=True,
                auto_accept=True,
            )
            await amf.start()

            # 2. Start SimulationWorld and EmuWebApp
            world = SimulationWorld(init_default_cells=False)
            web_port = _free_port("127.0.0.1")
            web_app = EmuWebApp(host="127.0.0.1", port=web_port, world=world)
            web_app.start()

            # 3. Start gNB with auto_mdt=True, inactivity release, and periodic GnbBroadcaster
            gnb_n2 = GnbN2Client(
                gnb_id=1,
                local_ip="127.0.0.2",
                amf_ip="127.0.0.5",
                amf_port=amf_port,
                clock=clock,
                trace_callback=_on_trace,
            )
            assert await gnb_n2.setup() is True

            gnb_air = AirClient(entity_id="gnb1", entity_type="gnb", air_port=air_port, pci=1, local_clock=clock)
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
                inactivity_timeout_s=0.5,
                auto_mdt=True,
                mdt_logging_interval="ms1280",
                mdt_logging_duration="min10",
                world=world,
            )

            gnb_bc = GnbBroadcaster(
                cell_id="gnb1",
                clock=clock,
                pci=1,
                tac=1,
                broadcast_callback=lambda ev: gnb_air.send(ev),
                trace_callback=_on_trace,
            )
            gnb_bc.start()

            # 4. Start UE at (100.0, 200.0) over AirProcess and initiate connection
            ue_air = AirClient(
                entity_id="ue1",
                entity_type="ue",
                air_port=air_port,
                pci=1,
                position=(100.0, 200.0),
                local_clock=clock,
            )
            ue_air.connect()

            usim = Usim(subscribers_path="data/subscribers.yaml")
            ue_rrc = UeRrcConnController(
                ue_id="ue1",
                clock=clock,
                air_client=ue_air,
                usim=usim,
                trace_callback=_on_trace,
                position=(100.0, 200.0),
            )

            await asyncio.sleep(0.02)
            ue_rrc.start_connection(preamble_index=16)

            await wait_until(lambda: ue_rrc.state == STATE_RRC_CONNECTED, clock, step_ms=10, timeout_ms=1000, sleep_s=0.008)

            # 5. Advance virtual clock through Registration -> auto_mdt (Immediate + Logged config)
            # -> GnbBroadcaster triggers autonomous MeasurementReport -> gNB inactivity timer releases UE
            await wait_until(
                lambda: (
                    len(gnb_rrc.measurement_reports) >= 1
                    and ue_rrc.logged_meas_config is not None
                    and ue_rrc.state == STATE_RRC_IDLE
                ),
                clock,
                step_ms=50,
                timeout_ms=6000,
                sleep_s=0.008,
            )

            assert len(gnb_rrc.measurement_reports) >= 1, "gNB did not autonomously receive Immediate MDT MeasurementReport"
            assert ue_rrc.logged_meas_config is not None, "UE did not autonomously receive LoggedMeasurementConfiguration"
            assert ue_rrc.state == STATE_RRC_IDLE, "gNB inactivity timer did not release UE to RRC_IDLE"

            # 6. Move UE via AirProcess in RRC_IDLE; loggingInterval timer records 3 points autonomously
            waypoints = [(120.0, 220.0), (150.0, 250.0), (180.0, 280.0)]
            for idx, (wx, wy) in enumerate(waypoints, start=1):
                ue_rrc.update_position(wx, wy)
                await wait_until(lambda i=idx: len(ue_rrc.logged_measurements) >= i, clock, step_ms=100, timeout_ms=4000, sleep_s=0.008)
                assert len(ue_rrc.logged_measurements) >= idx, f"UE failed to log MDT point #{idx} autonomously"

            # 7. Reconnect RRC -> ServiceRequest -> SecurityModeComplete -> UEInformationRequest -> Response
            ue_rrc.start_connection(preamble_index=17)

            await wait_until(lambda: ue_rrc.state == STATE_RRC_CONNECTED, clock, step_ms=10, timeout_ms=1000, sleep_s=0.008)
            await wait_until(lambda: len(gnb_rrc.mdt_reports) >= 3, clock, step_ms=20, timeout_ms=2400, sleep_s=0.008)

            assert len(gnb_rrc.mdt_reports) >= 3, f"gNB did not receive 3 logged MDT reports: {len(gnb_rrc.mdt_reports)}"

            # 8. Verify GET /api/world/mdt_logs REST API over real HTTP socket
            async with aiohttp.ClientSession() as session:
                async with session.get(
                    f"http://127.0.0.1:{web_port}/api/world/mdt_logs",
                    headers={"Origin": f"http://127.0.0.1:{web_port}"},
                ) as resp:
                    assert resp.status == 200, f"MDT API returned HTTP {resp.status}"
                    data = await resp.json()
                    assert data.get("status") == "ok"
                    logs = data.get("mdt_logs", [])
                    assert len(logs) >= 4, f"Expected >= 4 MDT logs (1 imm + 3 logged), got {len(logs)}"

                    imm_logs = [l for l in logs if l.get("mdt_type") == "immediate"]
                    assert len(imm_logs) >= 1, "Missing immediate MDT log in REST response"
                    assert abs(imm_logs[0]["x"] - 100.0) < 0.5
                    assert abs(imm_logs[0]["y"] - 200.0) < 0.5
                    assert -125.0 <= imm_logs[0]["rsrp"] <= -40.0

                    logged_logs = [l for l in logs if l.get("mdt_type") == "logged"]
                    assert len(logged_logs) >= 3, f"Expected >= 3 logged MDT points, got {len(logged_logs)}"
                    xs = [l["x"] for l in logged_logs]
                    assert any(abs(x - 120.0) < 0.5 for x in xs)
                    assert any(abs(x - 150.0) < 0.5 for x in xs)
                    assert any(abs(x - 180.0) < 0.5 for x in xs)

        finally:
            if web_app:
                web_app.stop()
            if gnb_bc:
                gnb_bc.stop()
            if gnb_rrc:
                gnb_rrc.stop()
            if ue_rrc and hasattr(ue_rrc, "nas") and ue_rrc.nas:
                ue_rrc.nas.cancel_all_timers()
            if ue_rrc:
                ue_rrc.stop()
            if ue_air:
                ue_air.close()
            if gnb_air:
                gnb_air.close()
            if gnb_n2:
                await gnb_n2.disconnect()
            if amf:
                await amf.stop()
            if ausf:
                await ausf.stop()
            if udm:
                await udm.stop()
            if air_proc:
                air_proc.stop()
            clock.close()
            writer.close()

    asyncio.run(_run())

    # 9. Wireshark / tshark unconditional validation
    _tshark_check_zero_malformed(pcap_path)

    f_meas_rep = _tshark_query(pcap_path, "nr-rrc.measurementReport_element")
    assert len(f_meas_rep) >= 1, "Missing UPER NR MeasurementReport"

    f_log_cfg = _tshark_query(pcap_path, "nr-rrc.loggedMeasurementConfiguration_r16_element")
    assert len(f_log_cfg) >= 1, "Missing UPER NR LoggedMeasurementConfiguration"

    f_rel = _tshark_query(pcap_path, "nr-rrc.rrcRelease_element")
    assert len(f_rel) >= 1, "Missing UPER NR RRCRelease"

    f_req = _tshark_query(pcap_path, "nr-rrc.rrcSetupRequest_element")
    assert len(f_req) >= 2, f"Expected at least 2 RRCSetupRequest (initial + reconnect), got {len(f_req)}"

    f_setup = _tshark_query(pcap_path, "nr-rrc.rrcSetup_element")
    assert len(f_setup) >= 2, f"Expected at least 2 RRCSetup, got {len(f_setup)}"

    f_comp = _tshark_query(pcap_path, "nr-rrc.rrcSetupComplete_element && nr-rrc.logMeasAvailable_r16")
    assert len(f_comp) >= 1, "Missing RRCSetupComplete indicating logMeasAvailable-r16"

    f_smc_cmp = _tshark_query(pcap_path, "nr-rrc.securityModeComplete_element")
    assert len(f_smc_cmp) >= 2, f"Expected SecurityModeComplete on initial and reconnect, got {f_smc_cmp}"

    f_info_req = _tshark_query(pcap_path, "nr-rrc.ueInformationRequest_r16_element && nr-rrc.logMeasReportReq_r16")
    assert len(f_info_req) >= 1, "Missing UEInformationRequest with logMeasReportReq-r16"

    f_info_res = _tshark_query(pcap_path, "nr-rrc.ueInformationResponse_r16_element")
    assert len(f_info_res) >= 1, "Missing UEInformationResponse with logMeasReport-r16"

    f_ngap_ho = _tshark_query(pcap_path, "ngap.procedureCode == 12")
    assert len(f_ngap_ho) == 0, f"Immediate MDT measId=2 must NOT trigger NGAP HandoverRequired, got {f_ngap_ho}"

    assert (
        f_meas_rep[0]
        < f_log_cfg[0]
        < f_rel[0]
        < f_req[-1]
        < f_setup[-1]
        < f_comp[-1]
        < f_smc_cmp[-1]
        < f_info_req[0]
        < f_info_res[0]
    ), (
        f"3GPP MDT order violation: meas={f_meas_rep[0]}, log_cfg={f_log_cfg[0]}, rel={f_rel[0]}, "
        f"req={f_req[-1]}, setup={f_setup[-1]}, comp={f_comp[-1]}, smc_cmp={f_smc_cmp[-1]}, "
        f"info_req={f_info_req[0]}, info_res={f_info_res[0]}"
    )


def test_t10_2_web_canvas_mdt_e2e(tmp_path) -> None:
    """Verify WebSocket mdt_record push & Canvas MDT RSRP layer rendering in Playwright."""
    screenshot_path = str(tmp_path / "mdt_canvas.png")
    world = SimulationWorld(init_default_cells=True)
    web_port = _free_port("127.0.0.1")
    app = EmuWebApp(host="127.0.0.1", port=web_port, world=world)
    app.start()

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=CHROME_PATH, headless=True)
            page = browser.new_page(viewport={"width": 1280, "height": 800})
            page.goto(f"http://127.0.0.1:{web_port}/", wait_until="networkidle")
            page.wait_for_selector("#sim-map-canvas", state="visible")
            page.wait_for_selector("#btn-mdt-toggle", state="visible")
            page.wait_for_function("() => window.simMap !== undefined")

            # Emit real-time MDT records through SimulationWorld -> WebSocket mdt_record
            world.record_mdt_log(x=100.0, y=200.0, rsrp=-78.5, rsrq=-9.0, timestamp=100, mdt_type="immediate", ue_id="ue1")
            world.record_mdt_log(x=150.0, y=250.0, rsrp=-88.2, rsrq=-10.1, timestamp=1380, mdt_type="logged", ue_id="ue1")
            world.record_mdt_log(x=220.0, y=300.0, rsrp=-102.4, rsrq=-11.5, timestamp=2660, mdt_type="logged", ue_id="ue1")

            page.wait_for_function("() => window.simMap && window.simMap.mdtLogs && window.simMap.mdtLogs.length >= 3", timeout=5000)
            count = page.evaluate("() => window.simMap.mdtLogs.length")
            assert count == 3

            # Verify MDT toggle updates state & button text
            assert page.evaluate("() => window.simMap.showMdtLayer") is True
            page.screenshot(path=screenshot_path)
            assert os.path.exists(screenshot_path) and os.path.getsize(screenshot_path) > 5000

            page.click("#btn-mdt-toggle")
            assert page.evaluate("() => window.simMap.showMdtLayer") is False
            page.click("#btn-mdt-toggle")
            assert page.evaluate("() => window.simMap.showMdtLayer") is True

            browser.close()
    finally:
        app.stop()
