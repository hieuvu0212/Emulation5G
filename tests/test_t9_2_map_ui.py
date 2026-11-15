"""Tests for Task T9.2: Flat Meter Map UI and Interactive Movement Control.

Covers:
1. Zero external dependency audit (100% offline, 0 CDN, 0 external requests).
2. Static file routing & Map DOM elements (Canvas, Controls, Tabs, Legend).
3. WebSocket real-time drag-and-drop & keyboard control actions.
4. Heatmap grid delivery & UE RRC state visual representation.
"""

import asyncio
import json
from pathlib import Path
import re
import socket
from typing import Any, Dict, List

import aiohttp
import pytest

from emu5g.web.app import EmuWebApp

STATIC_DIR = Path(__file__).parent.parent / "emu5g" / "web" / "static"


def get_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.100", 0))
        return s.getsockname()[1]


def test_1_zero_external_dependency_audit():
    """Test 1: Verify 100% network isolation (0 CDN, 0 remote scripts/fonts/stylesheets)."""
    assert STATIC_DIR.exists()
    static_files = list(STATIC_DIR.glob("*"))
    assert len(static_files) >= 3, "Expected at least index.html, style.css, dashboard.js"

    # URL regex matching http:// or https://
    url_pattern = re.compile(r'https?://[^\s"\'<>)]+')

    for file_path in static_files:
        if file_path.is_file():
            content = file_path.read_text(encoding="utf-8")
            matches = url_pattern.findall(content)
            for url in matches:
                # Only standard SVG namespace is allowed as non-network metadata
                assert url in (
                    "http://www.w3.org/2000/svg",
                    "http://www.w3.org/1999/xlink",
                ), f"Prohibited external network URL '{url}' found in {file_path.name}"


def test_2_static_routing_and_map_ui_elements():
    """Test 2: HTTP GET / and static assets return 200 with required Map DOM elements."""
    port = get_free_port()
    app = EmuWebApp(host="127.0.0.100", port=port)
    app.start()

    async def check():
        async with aiohttp.ClientSession() as session:
            # 1. Check index.html
            async with session.get(f"http://127.0.0.100:{port}/") as resp:
                assert resp.status == 200
                html = await resp.text()
                # Required map elements per T9.2 specification
                assert "sim-map-canvas" in html
                assert "tab-btn-map" in html
                assert "tab-btn-sequence" in html
                assert "btn-heatmap-toggle" in html
                assert "btn-zoom-in" in html
                assert "btn-zoom-out" in html
                assert "btn-reset-view" in html
                assert "btn-waypoint-mode" in html
                assert "select-active-ue" in html
                assert "btn-clock-run" in html
                assert "btn-clock-pause" in html
                assert "btn-clock-step" in html
                assert "map-legend" in html

            # 2. Check style.css
            async with session.get(f"http://127.0.0.100:{port}/static/style.css") as resp:
                assert resp.status == 200
                css = await resp.text()
                assert "#sim-map-canvas" in css
                assert ".map-toolbar" in css
                assert ".map-legend" in css

            # 3. Check dashboard.js
            async with session.get(f"http://127.0.0.100:{port}/static/dashboard.js") as resp:
                assert resp.status == 200
                js = await resp.text()
                assert "SimulationMap" in js
                assert "worldToScreen" in js
                assert "screenToWorld" in js
                assert "update_ue_position" in js
                assert "renderHeatmap" in js

    try:
        asyncio.run(check())
    finally:
        app.stop()


def test_3_websocket_drag_and_keyboard_interaction():
    """Test 3: WebSocket client interacts via drag & drop and keyboard action payloads."""
    port = get_free_port()
    app = EmuWebApp(host="127.0.0.100", port=port)
    app.start()

    async def check():
        async with aiohttp.ClientSession() as session:
            headers = {"Origin": f"http://127.0.0.100:{port}"}

            # 1. Connect WebSocket
            async with session.ws_connect(f"http://127.0.0.100:{port}/ws", headers=headers) as ws:
                # Add UE via REST
                ue_payload = {
                    "id": "ue_map_drag",
                    "supi": "imsi-001010000000001",
                    "pos": [0.0, 0.0],
                }
                async with session.post(
                    f"http://127.0.0.100:{port}/api/world/ues", json=ue_payload, headers=headers
                ) as resp:
                    assert resp.status == 201

                # 2. Simulate drag-and-drop mouse movement (sends update_ue_position)
                drag_action = {
                    "action": "update_ue_position",
                    "ue_id": "ue_map_drag",
                    "pos": [150.0, -250.0],
                }
                await ws.send_str(json.dumps(drag_action))

                received_drag_pos = False
                for _ in range(5):
                    msg = await ws.receive(timeout=1.0)
                    if msg.type == aiohttp.WSMsgType.TEXT:
                        data = json.loads(msg.data)
                        if data.get("type") == "ue_moved" and data.get("ue", {}).get("id") == "ue_map_drag":
                            if data["ue"]["pos"] == [150.0, -250.0]:
                                received_drag_pos = True
                                break

                assert received_drag_pos, "Did not receive updated position from drag action"

                # 3. Simulate keyboard step move (+10m along X axis via ArrowRight / 'D')
                kb_action = {
                    "action": "update_ue_position",
                    "ue_id": "ue_map_drag",
                    "pos": [160.0, -250.0],
                }
                await ws.send_str(json.dumps(kb_action))

                received_kb_pos = False
                for _ in range(5):
                    msg = await ws.receive(timeout=1.0)
                    if msg.type == aiohttp.WSMsgType.TEXT:
                        data = json.loads(msg.data)
                        if data.get("type") == "ue_moved" and data.get("ue", {}).get("id") == "ue_map_drag":
                            if data["ue"]["pos"] == [160.0, -250.0]:
                                received_kb_pos = True
                                break

                assert received_kb_pos, "Did not receive updated position from keyboard navigation action"

                # 4. Motion / waypoint update via REST broadcasts ue_motion_updated over WebSocket
                motion_payload = {"velocity": [12.5, -5.0], "waypoints": [[200.0, 200.0]]}
                async with session.put(
                    f"http://127.0.0.100:{port}/api/world/ues/ue_map_drag/motion",
                    json=motion_payload,
                    headers=headers,
                ) as resp:
                    assert resp.status == 200

                received_motion = False
                for _ in range(5):
                    msg = await ws.receive(timeout=1.0)
                    if msg.type == aiohttp.WSMsgType.TEXT:
                        data = json.loads(msg.data)
                        if data.get("type") == "ue_motion_updated" and data.get("ue", {}).get("id") == "ue_map_drag":
                            if data["ue"]["velocity"] == [12.5, -5.0]:
                                received_motion = True
                                break

                assert received_motion, "Did not receive ue_motion_updated broadcast over WebSocket"

    try:
        asyncio.run(check())
    finally:
        app.stop()


def test_4_heatmap_grid_and_rrc_state_visual_mapping():
    """Test 4: Heatmap grid calculation and RRC state updates for frontend rendering."""
    port = get_free_port()
    app = EmuWebApp(host="127.0.0.100", port=port)
    app.start()

    async def check():
        async with aiohttp.ClientSession() as session:
            headers = {"Origin": f"http://127.0.0.100:{port}"}

            # 1. Fetch RSRP heatmap matrix for coverage overlay
            query = "min_x=-100&max_x=100&min_y=-100&max_y=100&step_m=50"
            async with session.get(f"http://127.0.0.100:{port}/api/world/rsrp_map?{query}", headers=headers) as resp:
                assert resp.status == 200
                data = await resp.json()
                assert "grid" in data
                assert len(data["xs"]) == 5  # -100, -50, 0, 50, 100
                assert len(data["ys"]) == 5
                # Verify RSRP values are valid dBm numbers
                for row in data["grid"]:
                    for val in row:
                        assert -150.0 <= val <= 0.0

            # 2. Add UE and verify RRC state transitions reflected in world model
            ue_payload = {
                "id": "ue_state_demo",
                "supi": "imsi-001010000000002",
                "pos": [10.0, 10.0],
            }
            async with session.post(
                f"http://127.0.0.100:{port}/api/world/ues", json=ue_payload, headers=headers
            ) as resp:
                assert resp.status == 201

            # Transition to CONNECTED
            app.world.update_ue_state("ue_state_demo", state="RRC_CONNECTED", fgmm_state="5GMM-REGISTERED")
            ues = app.world.get_ues()
            demo_ue = next(u for u in ues if u["id"] == "ue_state_demo")
            assert demo_ue["state"] == "RRC_CONNECTED"
            assert demo_ue["fgmm_state"] == "5GMM-REGISTERED"

            # Transition to INACTIVE
            app.world.update_ue_state("ue_state_demo", state="RRC_INACTIVE")
            ues = app.world.get_ues()
            demo_ue = next(u for u in ues if u["id"] == "ue_state_demo")
            assert demo_ue["state"] == "RRC_INACTIVE"

            # Transition to IDLE
            app.world.update_ue_state("ue_state_demo", state="RRC_IDLE", fgmm_state="5GMM-DEREGISTERED")
            ues = app.world.get_ues()
            demo_ue = next(u for u in ues if u["id"] == "ue_state_demo")
            assert demo_ue["state"] == "RRC_IDLE"
            assert demo_ue["fgmm_state"] == "5GMM-DEREGISTERED"

    try:
        asyncio.run(check())
    finally:
        app.stop()
