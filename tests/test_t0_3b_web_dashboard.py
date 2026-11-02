"""Tests for Task T0.3b: Web Dashboard, Step Control, and Security Sanitization."""

import asyncio
import json
import socket
import struct
from typing import Any, Dict, List
import pytest

import aiohttp
from emu5g.web.app import (
    EmuWebApp,
    StepController,
    generate_png_diagram,
    generate_svg_diagram,
    is_loopback,
)


def get_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.100", 0))
        return s.getsockname()[1]


def test_1_get_index_returns_200():
    """Test 1: HTTP GET / returns 200 OK and dashboard HTML content."""
    port = get_free_port()
    app = EmuWebApp(host="127.0.0.100", port=port)
    app.start()

    async def check():
        async with aiohttp.ClientSession() as session:
            async with session.get(f"http://127.0.0.100:{port}/") as resp:
                assert resp.status == 200
                text = await resp.text()
                assert "Emu5G" in text
                assert "Tiếp (Step)" in text

    try:
        asyncio.run(check())
    finally:
        app.stop()


def test_2_ws_connection_allowed_and_forbidden_origin_rejected():
    """Test 2: WebSocket connection allowed with valid Origin; rejected with HTTP 403 on foreign Origin."""
    port = get_free_port()
    app = EmuWebApp(host="127.0.0.100", port=port)
    app.start()

    async def check():
        async with aiohttp.ClientSession() as session:
            # 1. Valid Origin
            valid_headers = {"Origin": f"http://127.0.0.100:{port}"}
            async with session.ws_connect(f"http://127.0.0.100:{port}/ws", headers=valid_headers) as ws:
                assert not ws.closed
                await ws.close()

            # 2. Unauthorized foreign Origin -> rejected with 403 Forbidden
            evil_headers = {"Origin": "http://evil-attacker.com"}
            with pytest.raises(aiohttp.WSServerHandshakeError) as exc_info:
                async with session.ws_connect(f"http://127.0.0.100:{port}/ws", headers=evil_headers):
                    pass
            assert exc_info.value.status == 403

    try:
        asyncio.run(check())
    finally:
        app.stop()


def test_3_step_mode_five_mock_messages_three_steps():
    """Test 3: Step mode with 5 mock messages - clicking 3 times releases exactly 3 messages."""
    port = get_free_port()

    # Create mock scenario with 5 messages and intermediate calc/state events
    mock_events = [
        {"run_id": "r1", "name": "Msg1 Preamble", "src": "UE", "dst": "gNB", "iface": "Uu", "kind": "msg"},
        {"run_id": "r1", "name": "Calc TA", "src": "gNB", "dst": "Air", "iface": "Uu", "kind": "calc"},
        {"run_id": "r1", "name": "Msg2 RAR", "src": "gNB", "dst": "UE", "iface": "Uu", "kind": "msg"},
        {"run_id": "r1", "name": "State Camped", "src": "UE", "dst": "UE", "iface": "Uu", "kind": "state", "state": "Camped Normally"},
        {"run_id": "r1", "name": "Msg3 RRCSetupRequest", "src": "UE", "dst": "gNB", "iface": "Uu", "kind": "msg"},
        {"run_id": "r1", "name": "Msg4 RRCSetup", "src": "gNB", "dst": "UE", "iface": "Uu", "kind": "msg"},
        {"run_id": "r1", "name": "Msg5 RRCSetupComplete", "src": "UE", "dst": "gNB", "iface": "Uu", "kind": "msg"},
    ]

    app = EmuWebApp(host="127.0.0.100", port=port, mock_events=mock_events)
    app.start()

    async def check():
        async with aiohttp.ClientSession() as session:
            valid_headers = {"Origin": f"http://127.0.0.100:{port}"}
            async with session.ws_connect(f"http://127.0.0.100:{port}/ws", headers=valid_headers) as ws:
                # Step 1: Click "Tiếp"
                await ws.send_str(json.dumps({"action": "step"}))
                await asyncio.sleep(0.05)
                assert app.step_controller.get_released_msg_count() == 1

                # Step 2: Click "Tiếp"
                await ws.send_str(json.dumps({"action": "step"}))
                await asyncio.sleep(0.05)
                assert app.step_controller.get_released_msg_count() == 2

                # Step 3: Click "Tiếp"
                await ws.send_str(json.dumps({"action": "step"}))
                await asyncio.sleep(0.05)
                # Exactly 3 kind=msg events have been released!
                assert app.step_controller.get_released_msg_count() == 3

                # Verify released message names
                released_names = [e["name"] for e in app.step_controller.get_released_events() if e.get("kind") == "msg"]
                assert released_names == ["Msg1 Preamble", "Msg2 RAR", "Msg3 RRCSetupRequest"]

                # Total released events include the accompanying calc and state events
                all_released = [e["name"] for e in app.step_controller.get_released_events()]
                assert "Calc TA" in all_released
                assert "State Camped" in all_released

    try:
        asyncio.run(check())
    finally:
        app.stop()


def test_4_xss_payload_escaped_in_svg_and_html():
    """Test 4: Event with XSS payload ('<script>alert(1)</script>') is strictly escaped in SVG and HTML."""
    events = [
        {
            "name": "<script>alert(1)</script>",
            "src": "UE",
            "dst": "gNB",
            "iface": "Uu",
            "kind": "msg",
            "proto": "nr-rrc",
        },
        {
            "name": "<img src=x onerror=alert(2)>",
            "src": "UE",
            "dst": "UE",
            "iface": "Uu",
            "kind": "calc",
        },
    ]

    svg = generate_svg_diagram(events)
    # Must NOT contain raw unescaped script tag or img tag
    assert "<script>" not in svg
    assert "</script>" not in svg
    assert "<img" not in svg
    # Must contain HTML-escaped entities
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in svg
    assert "&lt;img" in svg


def test_5_export_svg_and_png_dimensions_and_size():
    """Test 5: Exported SVG > 0 bytes; PNG >= 1200x800 px with valid PNG signature and IHDR."""
    events = [
        {"name": "NR MIB", "src": "gNB", "dst": "Air", "iface": "Uu", "kind": "msg"},
        {"name": "SIB1", "src": "gNB", "dst": "UE", "iface": "Uu", "kind": "msg"},
    ]

    # 1. SVG
    svg = generate_svg_diagram(events, width=1200, min_height=800)
    assert len(svg.encode("utf-8")) > 0
    assert svg.startswith("<svg")
    assert svg.strip().endswith("</svg>")

    # 2. PNG
    png_bytes = generate_png_diagram(events, width=1200, height=800)
    assert len(png_bytes) > 0
    # Check PNG 8-byte signature
    assert png_bytes[:8] == b"\x89PNG\r\n\x1a\n", "Invalid PNG file signature!"
    # Check IHDR chunk at offset 12
    assert png_bytes[12:16] == b"IHDR", "Missing IHDR chunk in PNG header!"
    width, height = struct.unpack(">II", png_bytes[16:24])
    assert width >= 1200, f"PNG width {width} < 1200 px"
    assert height >= 800, f"PNG height {height} < 800 px"


def test_6_non_loopback_host_binding_rejected():
    """Test 6: Binding to non-loopback host is rejected with ValueError (security check like Air)."""
    assert is_loopback("127.0.0.100") is True
    assert is_loopback("127.0.0.1") is True
    assert is_loopback("localhost") is True
    assert is_loopback("0.0.0.0") is False
    assert is_loopback("192.168.1.100") is False

    with pytest.raises(ValueError, match="prohibited for security"):
        EmuWebApp(host="0.0.0.0", port=8080)

    with pytest.raises(ValueError, match="prohibited for security"):
        EmuWebApp(host="192.168.1.50", port=8080)


def test_7_malformed_ws_payload_handled_gracefully():
    """Test 7: Malformed JSON or unexpected WS action is discarded without crashing server."""
    port = get_free_port()
    app = EmuWebApp(host="127.0.0.100", port=port)
    app.start()

    async def check():
        async with aiohttp.ClientSession() as session:
            valid_headers = {"Origin": f"http://127.0.0.100:{port}"}
            async with session.ws_connect(f"http://127.0.0.100:{port}/ws", headers=valid_headers) as ws:
                # Send non-JSON text
                await ws.send_str("NOT_JSON_DATA")
                # Send unknown action
                await ws.send_str(json.dumps({"action": "unknown_action_xyz"}))
                # Send non-dict JSON
                await ws.send_str(json.dumps(["some", "list"]))
                # Connection should stay open and server intact
                assert not ws.closed
                await ws.close()

    try:
        asyncio.run(check())
    finally:
        app.stop()
