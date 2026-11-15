"""Unit and Integration Tests for Task T9.1: Simulation World API and Clock Control."""

import asyncio
import json
import socket
from typing import Any, Dict, List
import pytest
import aiohttp

from emu5g.web.app import EmuWebApp, is_loopback
from emu5g.web.world import SimulationWorld, COORD_MIN_M, COORD_MAX_M


def get_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.100", 0))
        return s.getsockname()[1]


def test_1_security_origin_validation_and_loopback_restriction():
    """Test 1: Verify non-loopback host rejection and strict Origin validation."""
    # 1. Non-loopback host is rejected immediately
    with pytest.raises(ValueError, match="non-loopback"):
        EmuWebApp(host="192.168.1.100", port=8080)

    port = get_free_port()
    app = EmuWebApp(host="127.0.0.100", port=port)
    app.start()

    async def check():
        async with aiohttp.ClientSession() as session:
            valid_headers = {"Origin": f"http://127.0.0.100:{port}"}
            evil_headers = {"Origin": "http://malicious-site.com"}

            # 2. REST GET with evil Origin -> 403 Forbidden
            async with session.get(f"http://127.0.0.100:{port}/api/world", headers=evil_headers) as resp:
                assert resp.status == 403

            # 3. REST GET with valid Origin -> 200 OK
            async with session.get(f"http://127.0.0.100:{port}/api/world", headers=valid_headers) as resp:
                assert resp.status == 200
                data = await resp.json()
                assert "cells" in data
                assert "ues" in data

            # 4. WebSocket without Origin header -> rejected with 403
            with pytest.raises(aiohttp.WSServerHandshakeError) as exc_ws_no_origin:
                async with session.ws_connect(f"http://127.0.0.100:{port}/ws"):
                    pass
            assert exc_ws_no_origin.value.status == 403

            # 5. WebSocket with evil Origin -> rejected with 403
            with pytest.raises(aiohttp.WSServerHandshakeError) as exc_ws_evil:
                async with session.ws_connect(f"http://127.0.0.100:{port}/ws", headers=evil_headers):
                    pass
            assert exc_ws_evil.value.status == 403

            # 6. WebSocket with valid Origin -> success
            async with session.ws_connect(f"http://127.0.0.100:{port}/ws", headers=valid_headers) as ws:
                assert not ws.closed
                await ws.close()

    try:
        asyncio.run(check())
    finally:
        app.stop()


def test_2_defensive_boundaries_validation():
    """Test 2: Defensive boundary checks on coordinates, power, SUPI, and duplicate PCIs."""
    port = get_free_port()
    app = EmuWebApp(host="127.0.0.100", port=port)
    app.start()

    async def check():
        async with aiohttp.ClientSession() as session:
            headers = {"Origin": f"http://127.0.0.100:{port}"}

            # 1. Coordinate exceeds upper bound (> 50000 m)
            bad_cell_pos = {"id": "c_bad", "pci": 10, "pos": [60000.0, 0.0]}
            async with session.post(f"http://127.0.0.100:{port}/api/world/cells", json=bad_cell_pos, headers=headers) as resp:
                assert resp.status == 400
                err = await resp.json()
                assert "exceeds allowed range" in err["error"]

            # 2. Tx power exceeds limit (> 60 dBm)
            bad_cell_power = {"id": "c_bad2", "pci": 11, "pos": [0.0, 0.0], "tx_power_dbm": 70.0}
            async with session.post(f"http://127.0.0.100:{port}/api/world/cells", json=bad_cell_power, headers=headers) as resp:
                assert resp.status == 400

            # 3. Duplicate PCI (PCI 1 is already used by default gnb1)
            dup_pci = {"id": "c_dup", "pci": 1, "pos": [100.0, 100.0]}
            async with session.post(f"http://127.0.0.100:{port}/api/world/cells", json=dup_pci, headers=headers) as resp:
                assert resp.status == 400
                err = await resp.json()
                assert "already in use" in err["error"]

            # 4. SUPI not in subscribers database
            bad_supi_ue = {"id": "ue_fake", "supi": "imsi-999999999999999", "pos": [0.0, 0.0]}
            async with session.post(f"http://127.0.0.100:{port}/api/world/ues", json=bad_supi_ue, headers=headers) as resp:
                assert resp.status == 400
                err = await resp.json()
                assert "subscriber database" in err["error"]

            # 5. Non-existent cell / UE operations return 404
            async with session.put(f"http://127.0.0.100:{port}/api/world/cells/ghost_cell", json={"tx_power_dbm": 30.0}, headers=headers) as resp:
                assert resp.status == 404
            async with session.delete(f"http://127.0.0.100:{port}/api/world/cells/ghost_cell", headers=headers) as resp:
                assert resp.status == 404
            async with session.put(f"http://127.0.0.100:{port}/api/world/ues/ghost_ue/position", json={"pos": [0.0, 0.0]}, headers=headers) as resp:
                assert resp.status == 404

    try:
        asyncio.run(check())
    finally:
        app.stop()


def test_3_base_station_crud():
    """Test 3: CRUD operations for Base Stations (gNB/eNB)."""
    port = get_free_port()
    app = EmuWebApp(host="127.0.0.100", port=port)
    app.start()

    async def check():
        async with aiohttp.ClientSession() as session:
            headers = {"Origin": f"http://127.0.0.100:{port}"}

            # Initial world has 1 default cell (gnb1)
            async with session.get(f"http://127.0.0.100:{port}/api/world", headers=headers) as resp:
                data = await resp.json()
                assert len(data["cells"]) == 1
                assert data["cells"][0]["id"] == "gnb1"

            # 1. Create new gNB2
            new_cell = {
                "id": "gnb2",
                "pci": 2,
                "band": "n78",
                "pos": [1000.0, 0.0],
                "tx_power_dbm": 43.0,
                "cell_type": "gnb",
            }
            async with session.post(f"http://127.0.0.100:{port}/api/world/cells", json=new_cell, headers=headers) as resp:
                assert resp.status == 201
                cell_res = await resp.json()
                assert cell_res["id"] == "gnb2"
                assert cell_res["pci"] == 2
                assert cell_res["band"] == "n78"
                assert cell_res["fc_ghz"] == 3.5

            # 2. Verify state has 2 cells
            async with session.get(f"http://127.0.0.100:{port}/api/world", headers=headers) as resp:
                data = await resp.json()
                assert len(data["cells"]) == 2

            # 3. Update gNB2 position and power
            update_data = {"pos": [1200.0, 50.0], "tx_power_dbm": 45.0}
            async with session.put(f"http://127.0.0.100:{port}/api/world/cells/gnb2", json=update_data, headers=headers) as resp:
                assert resp.status == 200
                updated = await resp.json()
                assert updated["pos"] == [1200.0, 50.0]
                assert updated["tx_power_dbm"] == 45.0

            # 4. Delete gNB2
            async with session.delete(f"http://127.0.0.100:{port}/api/world/cells/gnb2", headers=headers) as resp:
                assert resp.status == 200

            # 5. Verify back to 1 cell
            async with session.get(f"http://127.0.0.100:{port}/api/world", headers=headers) as resp:
                data = await resp.json()
                assert len(data["cells"]) == 1
                assert data["cells"][0]["id"] == "gnb1"

    try:
        asyncio.run(check())
    finally:
        app.stop()


def test_4_ue_crud_motion_and_rsrp_update():
    """Test 4: CRUD operations for UE, position updates, velocity/waypoints, and RSRP tracking."""
    port = get_free_port()
    app = EmuWebApp(host="127.0.0.100", port=port)
    app.start()

    async def check():
        async with aiohttp.ClientSession() as session:
            headers = {"Origin": f"http://127.0.0.100:{port}"}

            # 1. Add UE close to gNB1 (pos [50, 0])
            ue_req = {
                "id": "ue1",
                "supi": "imsi-001010000000001",
                "pos": [50.0, 0.0],
                "velocity": [0.0, 0.0],
            }
            async with session.post(f"http://127.0.0.100:{port}/api/world/ues", json=ue_req, headers=headers) as resp:
                assert resp.status == 201
                ue_res = await resp.json()
                assert ue_res["id"] == "ue1"
                assert ue_res["serving_cell"] == 1
                initial_rsrp = ue_res["rsrp_dbm"]
                assert -95.0 < initial_rsrp < -60.0, f"RSRP at 50m should be strong: {initial_rsrp}"

            # 2. Add gNB2 at x=2000 m
            gnb2 = {"id": "gnb2", "pci": 2, "band": "n41", "pos": [2000.0, 0.0], "tx_power_dbm": 46.0}
            async with session.post(f"http://127.0.0.100:{port}/api/world/cells", json=gnb2, headers=headers) as resp:
                assert resp.status == 201

            # 3. Move UE to x=1950 m (close to gNB2)
            move_req = {"pos": [1950.0, 0.0]}
            async with session.put(f"http://127.0.0.100:{port}/api/world/ues/ue1/position", json=move_req, headers=headers) as resp:
                assert resp.status == 200
                moved = await resp.json()
                assert moved["pos"] == [1950.0, 0.0]
                # Best serving cell should now be gNB2 (PCI 2)
                assert moved["serving_cell"] == 2
                assert -95.0 < moved["rsrp_dbm"] < -60.0

            # 4. Set velocity and waypoints
            motion_req = {
                "velocity": [10.0, 5.0],
                "waypoints": [[1950.0, 0.0], [2100.0, 100.0], [2200.0, 200.0]],
            }
            async with session.put(f"http://127.0.0.100:{port}/api/world/ues/ue1/motion", json=motion_req, headers=headers) as resp:
                assert resp.status == 200
                motion_res = await resp.json()
                assert motion_res["velocity"] == [10.0, 5.0]
                assert len(motion_res["waypoints"]) == 3

            # 5. Delete UE
            async with session.delete(f"http://127.0.0.100:{port}/api/world/ues/ue1", headers=headers) as resp:
                assert resp.status == 200

            # Verify no UEs remaining
            async with session.get(f"http://127.0.0.100:{port}/api/world", headers=headers) as resp:
                data = await resp.json()
                assert len(data["ues"]) == 0

    try:
        asyncio.run(check())
    finally:
        app.stop()


def test_5_clock_control_rest_and_ws():
    """Test 5: Clock controls (run, pause, step) via REST API and StepController."""
    port = get_free_port()
    app = EmuWebApp(host="127.0.0.100", port=port)
    app.start()

    async def check():
        async with aiohttp.ClientSession() as session:
            headers = {"Origin": f"http://127.0.0.100:{port}"}

            # 1. Pause clock
            async with session.post(f"http://127.0.0.100:{port}/api/world/clock/pause", headers=headers) as resp:
                assert resp.status == 200
                assert (await resp.json())["status"] == "paused"

            # 2. Step clock with delta_ms
            async with session.post(f"http://127.0.0.100:{port}/api/world/clock/step", json={"delta_ms": 10}, headers=headers) as resp:
                assert resp.status == 200
                assert (await resp.json())["status"] == "stepped"

            # 3. Resume clock
            async with session.post(f"http://127.0.0.100:{port}/api/world/clock/run", headers=headers) as resp:
                assert resp.status == 200
                assert (await resp.json())["status"] == "running"

    try:
        asyncio.run(check())
    finally:
        app.stop()


def test_6_rsrp_heatmap_and_ws_realtime_broadcast():
    """Test 6: RSRP heatmap matrix endpoint and real-time WebSocket broadcast."""
    port = get_free_port()
    app = EmuWebApp(host="127.0.0.100", port=port)
    app.start()

    async def check():
        async with aiohttp.ClientSession() as session:
            headers = {"Origin": f"http://127.0.0.100:{port}"}

            # 1. Check RSRP heatmap grid
            query = "min_x=-200&max_x=200&min_y=-200&max_y=200&step_m=100"
            async with session.get(f"http://127.0.0.100:{port}/api/world/rsrp_map?{query}", headers=headers) as resp:
                assert resp.status == 200
                grid_data = await resp.json()
                assert "grid" in grid_data
                assert "xs" in grid_data
                assert "ys" in grid_data
                assert len(grid_data["xs"]) == 5  # -200, -100, 0, 100, 200
                assert len(grid_data["ys"]) == 5
                # Center point (0, 0) is right at gNB1 position -> should have strong signal
                center_row = grid_data["grid"][2]
                center_val = center_row[2]
                # In 3GPP TR 38.901 UMa at 25m tower height with 3276 RE power split, RSRP is around -65.8 dBm
                assert -75.0 < center_val < -50.0

            # 2. Connect via WebSocket
            async with session.ws_connect(f"http://127.0.0.100:{port}/ws", headers=headers) as ws:
                # Query initial world state via action
                await ws.send_str(json.dumps({"action": "get_world"}))
                init_msg = await ws.receive_json()
                assert init_msg["type"] == "world"

                # Add a UE via REST
                ue_data = {"id": "ue_stream", "supi": "imsi-001010000000002", "pos": [0.0, 0.0]}
                async with session.post(f"http://127.0.0.100:{port}/api/world/ues", json=ue_data, headers=headers) as resp:
                    assert resp.status == 201

                # Send position update action through WebSocket
                ws_action = {
                    "action": "update_ue_position",
                    "ue_id": "ue_stream",
                    "pos": [300.0, 400.0],
                }
                await ws.send_str(json.dumps(ws_action))

                # Expect broadcast event for ue_moved with updated position
                received_update = False
                for _ in range(5):
                    msg = await ws.receive()
                    if msg.type == aiohttp.WSMsgType.TEXT:
                        ev = json.loads(msg.data)
                        if ev.get("type") == "ue_moved" and ev["ue"]["id"] == "ue_stream":
                            if ev["ue"]["pos"] == [300.0, 400.0]:
                                received_update = True
                                break

                assert received_update, "Expected ue_moved broadcast over WebSocket"

    try:
        asyncio.run(check())
    finally:
        app.stop()
