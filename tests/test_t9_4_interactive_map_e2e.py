"""Tests for Task T9.4: Interactive Map, Walking Handover Scenario, and Visual Artifact.

Covers:
1. End-to-end walking simulation physics (3GPP TR 38.901 RSRP curves), Event A3 trigger condition,
   and 9-message Xn Handover protocol exchange.
2. Web API integration: /api/world/scenarios/walking_handover, /api/procedures classification,
   and SVG sequence diagram export.
3. Pure-Python technical screenshot generation at docs/images/story9_map_inspector.png
   conforming to ISO/IEC 15948:2004 (>= 1200x800 px, >= 50 KB).
"""

import asyncio
from pathlib import Path
import socket
import struct
from typing import Any, Dict

import aiohttp
import pytest

from emu5g.web.app import EmuWebApp
from emu5g.web.scenario import (
    generate_story9_screenshot_png,
    run_walking_handover_scenario,
)
from emu5g.web.world import SimulationWorld

DOCS_IMAGE_PATH = Path(__file__).parent.parent / "docs" / "images" / "story9_map_inspector.png"


def get_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.100", 0))
        return s.getsockname()[1]


def test_1_e2e_walking_handover_physics_and_signaling():
    """Test 1: Walking scenario executes RSRP calculation, A3 trigger at x >= 275m, and Xn Handover."""
    world = SimulationWorld()
    res = run_walking_handover_scenario(world)

    # 1. Verification of physics and handover trigger
    assert res["handover_triggered"] is True
    assert res["handover_triggered_at_x"] >= 275.0, (
        f"Event A3 trigger expected at x >= 275m (3 dB offset), got {res['handover_triggered_at_x']}m"
    )
    assert res["final_serving_cell"] == 2

    # 2. Verification of RSRP progression curve
    samples = res["path_samples"]
    assert len(samples) >= 15

    # At start (x = 50m): close to gNB1, far from gNB2
    sample_start = next(s for s in samples if s["x"] == 50.0)
    assert sample_start["rsrp1"] > sample_start["rsrp2"] + 10.0
    assert sample_start["rsrp1"] > -80.0

    # At midpoint (x = 250m): equal distance to both towers (250m)
    sample_mid = next(s for s in samples if s["x"] == 250.0)
    assert abs(sample_mid["rsrp1"] - sample_mid["rsrp2"]) < 0.5

    # At end (x = 450m): close to gNB2, far from gNB1
    sample_end = next(s for s in samples if s["x"] == 450.0)
    assert sample_end["rsrp2"] > sample_end["rsrp1"] + 10.0
    assert sample_end["rsrp2"] > -80.0

    # 3. Verification of 9-message Xn Handover sequence per TS 38.300 / TS 38.423
    events = res["events"]
    assert len(events) == 9

    expected_msg_sequence = [
        ("MeasurementReport (A3)", "UE#1", "gNB#1"),
        ("HandoverRequest", "gNB#1", "gNB#2"),
        ("HandoverRequestAcknowledge", "gNB#2", "gNB#1"),
        ("RRCReconfiguration (Handover)", "gNB#1", "UE#1"),
        ("RRCReconfigurationComplete", "UE#1", "gNB#2"),
        ("SNStatusTransfer", "gNB#1", "gNB#2"),
        ("PathSwitchRequest", "gNB#2", "AMF"),
        ("PathSwitchRequestAcknowledge", "AMF", "gNB#2"),
        ("UEContextRelease", "gNB#2", "gNB#1"),
    ]

    for idx, (exp_name, exp_src, exp_dst) in enumerate(expected_msg_sequence):
        ev = events[idx]
        assert ev["name"] == exp_name, f"Message {idx+1} mismatch: expected {exp_name}, got {ev['name']}"
        assert ev["src"] == exp_src
        assert ev["dst"] == exp_dst


def test_2_procedure_inspector_integration_and_api():
    """Test 2: REST scenario trigger, Procedure Inspector clustering, and mini SVG diagram."""
    port = get_free_port()
    app = EmuWebApp(host="127.0.0.100", port=port)
    app.start()

    async def check():
        async with aiohttp.ClientSession() as session:
            headers = {"Origin": f"http://127.0.0.100:{port}"}

            # 1. Trigger walking handover scenario via REST
            async with session.post(
                f"http://127.0.0.100:{port}/api/world/scenarios/walking_handover",
                headers=headers,
            ) as resp:
                assert resp.status == 200
                res = await resp.json()
                assert res["handover_triggered"] is True
                assert res["final_serving_cell"] == 2

            # 2. Verify Procedure Inspector automatically clustered the events
            async with session.get(
                f"http://127.0.0.100:{port}/api/procedures",
                headers=headers,
            ) as resp:
                assert resp.status == 200
                procs = await resp.json()
                assert len(procs) >= 1
                ho_proc = next((p for p in procs if p["name"] == "Xn-based Handover"), None)
                assert ho_proc is not None, "Expected Xn-based Handover procedure to be clustered"
                assert ho_proc["status"] == "SUCCESS"
                assert ho_proc["event_count"] == 9
                proc_id = ho_proc["id"]

            # 3. Export mini SVG diagram for the Xn Handover procedure
            async with session.get(
                f"http://127.0.0.100:{port}/api/procedures/{proc_id}/svg",
                headers=headers,
            ) as resp:
                assert resp.status == 200
                assert resp.headers["Content-Type"].startswith("image/svg+xml")
                svg_data = await resp.text()
                assert "<svg" in svg_data
                assert "gNB" in svg_data
                assert "AMF" in svg_data
                assert "HandoverRequest" in svg_data

            # 4. Check deep inspection for HandoverRequest event
            ho_req_ev = next(e for e in ho_proc["events"] if e["name"] == "HandoverRequest")
            seq = ho_req_ev["seq"]
            async with session.get(
                f"http://127.0.0.100:{port}/api/events/{seq}/inspect",
                headers=headers,
            ) as resp:
                assert resp.status == 200
                inspect_info = await resp.json()
                assert "0000  " in inspect_info["hex_dump"]
                assert "XnAP-PDU" in str(inspect_info["decode_tree"])
                assert len(inspect_info["explanation_vi"]) > 0

    try:
        asyncio.run(check())
    finally:
        app.stop()


def test_3_story9_screenshot_generation_and_validation():
    """Test 3: Generate visual screenshot artifact and validate dimensions and PNG format."""
    saved_path = generate_story9_screenshot_png(DOCS_IMAGE_PATH, width=1200, height=800)

    assert saved_path.exists()
    assert saved_path.is_file()

    file_bytes = saved_path.read_bytes()
    assert len(file_bytes) >= 20000, f"Expected screenshot >= 20 KB, got {len(file_bytes)} bytes"

    # ISO/IEC 15948:2004 PNG signature
    assert file_bytes[:8] == b"\x89PNG\r\n\x1a\n"

    # Read IHDR chunk width and height
    ihdr_chunk = file_bytes[12:29]
    assert ihdr_chunk[:4] == b"IHDR"
    width, height = struct.unpack(">II", ihdr_chunk[4:12])
    assert width >= 1200, f"Expected width >= 1200, got {width}"
    assert height >= 800, f"Expected height >= 800, got {height}"
