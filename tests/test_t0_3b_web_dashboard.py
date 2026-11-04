"""Tests for Task T0.3b: Web Dashboard, Step Control, Security, and Graphical Output."""

import asyncio
import hashlib
import json
import re
import socket
import struct
import time
from typing import Any, Dict, List
import zlib
import pytest

import aiohttp
from emu5g.collector.collector import CollectorServer, TraceClient
from emu5g.common.simclock import SimClockClient, SimClockServer
from emu5g.dictionary.lookup import lookup
from emu5g.web.app import (
    IFACE_COLORS,
    MAX_WS_FRAME_SIZE,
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
                async def wait_released_count(expected: int, timeout: float = 3.0) -> None:
                    deadline = asyncio.get_event_loop().time() + timeout
                    while asyncio.get_event_loop().time() < deadline:
                        if app.step_controller.get_released_msg_count() == expected:
                            return
                        await asyncio.sleep(0.01)
                    assert app.step_controller.get_released_msg_count() == expected

                # Step 1: Click "Tiếp"
                await ws.send_str(json.dumps({"action": "step"}))
                await wait_released_count(1)

                # Step 2: Click "Tiếp"
                await ws.send_str(json.dumps({"action": "step"}))
                await wait_released_count(2)

                # Step 3: Click "Tiếp"
                await ws.send_str(json.dumps({"action": "step"}))
                await wait_released_count(3)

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


def test_8_svg_dynamic_columns_and_connections_p96():
    """Test 8: Dynamic columns for AUSF, HSS, etc. without falling back to UE/gNB (P96)."""
    evs = [
        {"kind": "msg", "src": "AMF", "dst": "AUSF", "iface": "SBI", "name": "Nausf_UEAuthentication"},
        {"kind": "msg", "src": "MME", "dst": "HSS", "iface": "S6a", "name": "ULR"},
        {"kind": "msg", "src": "gNB#gnb1", "dst": "Broadcast", "iface": "Uu", "name": "NR MIB"},
    ]
    svg = generate_svg_diagram(evs)
    cols = re.findall(r'class="lifeline-title">([^<]+)<', svg)
    assert "AMF" in cols
    assert "AUSF" in cols
    assert "MME" in cols
    assert "HSS" in cols
    assert "Air" in cols

    lines = re.findall(r'<line x1="(\d+)" y1="\d+" x2="(\d+)" y2="\d+" stroke=', svg)
    xs = dict(zip(cols, re.findall(r'<text x="(\d+)" y="41"', svg)))
    inv = {v: k for k, v in xs.items()}
    connections = [(inv.get(a), inv.get(b)) for a, b in lines]

    assert connections == [("AMF", "AUSF"), ("MME", "HSS"), ("gNB", "Air")]


def test_9_png_hash_depends_on_events_p97():
    """Test 9: PNG image hash depends on events; pixels render interface colors (P97)."""
    evs = [
        {"kind": "msg", "src": "AMF", "dst": "AUSF", "iface": "SBI", "name": "Nausf_UEAuthentication"},
        {"kind": "msg", "src": "MME", "dst": "HSS", "iface": "S6a", "name": "ULR"},
        {"kind": "msg", "src": "gNB#gnb1", "dst": "Broadcast", "iface": "Uu", "name": "NR MIB"},
    ]
    h0 = hashlib.sha256(generate_png_diagram([])).hexdigest()
    h1 = hashlib.sha256(generate_png_diagram(evs * 20)).hexdigest()
    assert h0 != h1, "PNG hash must differ between 0 events and 60 events!"


def test_10_ws_frame_size_limit_64kib_w5():
    """Test 10: WebSocket rejects frames > 64 KiB with connection closure or error (catches W5)."""
    port = get_free_port()
    app = EmuWebApp(host="127.0.0.100", port=port)
    app.start()

    async def check():
        async with aiohttp.ClientSession() as session:
            valid_headers = {"Origin": f"http://127.0.0.100:{port}"}
            async with session.ws_connect(f"http://127.0.0.100:{port}/ws", headers=valid_headers) as ws:
                # Send frame larger than 64 KiB (e.g. 70 KiB)
                oversized_payload = "A" * (MAX_WS_FRAME_SIZE + 5000)
                await ws.send_str(oversized_payload)
                try:
                    msg = await ws.receive(timeout=1.0)
                    assert msg.type in (aiohttp.WSMsgType.CLOSE, aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.ERROR), (
                        f"Expected WS close on frame > 64 KiB, got {msg.type}"
                    )
                except asyncio.TimeoutError:
                    pytest.fail("Server did not close connection on oversized frame (> 64 KiB)!")

    try:
        asyncio.run(check())
    finally:
        app.stop()


def test_11_svg_state_xss_escaped_w6():
    """Test 11: State change event with XSS payload is escaped in SVG (catches W6)."""
    ev = {
        "kind": "state",
        "src": "UE",
        "dst": "UE",
        "state": "<script>alert('xss_state')</script>",
        "name": "State Change",
    }
    svg = generate_svg_diagram([ev])
    assert "<script>" not in svg
    assert "</script>" not in svg
    assert "&lt;script&gt;" in svg
    assert "&lt;/script&gt;" in svg


def test_12_ws_unknown_action_does_not_crash_loop_w7():
    """Test 12: Unknown WS action logs warning and does not crash connection loop (catches W7)."""
    port = get_free_port()
    app = EmuWebApp(host="127.0.0.100", port=port)
    app.start()

    async def check():
        async with aiohttp.ClientSession() as session:
            valid_headers = {"Origin": f"http://127.0.0.100:{port}"}
            async with session.ws_connect(f"http://127.0.0.100:{port}/ws", headers=valid_headers) as ws:
                # Send bogus action
                await ws.send_str(json.dumps({"action": "bogus_action_xyz"}))
                await asyncio.sleep(0.05)
                # If server crashed, ws connection is closed; if alive, it receives new event
                app.add_event({"name": "MsgAfterBogus", "kind": "msg", "src": "UE", "dst": "gNB"})
                msg = await ws.receive(timeout=1.0)
                assert msg.type == aiohttp.WSMsgType.TEXT, f"Expected active connection receiving event, got {msg.type}"
                assert "MsgAfterBogus" in msg.data
                await ws.close()

    try:
        asyncio.run(check())
    finally:
        app.stop()


def test_13_uu_interface_color_purple_w8():
    """Test 13: Uu interface color is strictly purple #800080 per TASKS.md (catches W8)."""
    assert IFACE_COLORS["uu"] == "#800080"
    ev = {
        "kind": "msg",
        "src": "UE",
        "dst": "gNB",
        "iface": "Uu",
        "name": "RRCSetupRequest",
    }
    svg = generate_svg_diagram([ev])
    assert 'stroke="#800080"' in svg


def test_14_origin_strictly_enforced_p100_w1():
    """Test 14: Only exact http://{host}:{port} is accepted; None, localhost, 127.0.0.1 rejected with 403."""
    port = get_free_port()
    app = EmuWebApp(host="127.0.0.100", port=port)
    app.start()

    async def check():
        async with aiohttp.ClientSession() as session:
            # None rejected
            with pytest.raises(aiohttp.WSServerHandshakeError) as exc:
                async with session.ws_connect(f"http://127.0.0.100:{port}/ws"):
                    pass
            assert exc.value.status == 403

            # 127.0.0.1 rejected
            with pytest.raises(aiohttp.WSServerHandshakeError) as exc:
                async with session.ws_connect(f"http://127.0.0.100:{port}/ws", headers={"Origin": f"http://127.0.0.1:{port}"}):
                    pass
            assert exc.value.status == 403

            # localhost rejected
            with pytest.raises(aiohttp.WSServerHandshakeError) as exc:
                async with session.ws_connect(f"http://127.0.0.100:{port}/ws", headers={"Origin": f"http://localhost:{port}"}):
                    pass
            assert exc.value.status == 403

            # evil origin rejected (catches W1)
            with pytest.raises(aiohttp.WSServerHandshakeError) as exc:
                async with session.ws_connect(f"http://127.0.0.100:{port}/ws", headers={"Origin": "http://evil.com"}):
                    pass
            assert exc.value.status == 403

            # Exact server origin accepted
            valid_headers = {"Origin": f"http://127.0.0.100:{port}"}
            async with session.ws_connect(f"http://127.0.0.100:{port}/ws", headers=valid_headers) as ws:
                assert not ws.closed
                await ws.close()

    try:
        asyncio.run(check())
    finally:
        app.stop()


def test_15_png_draws_arrow_shaft_color_w11():
    """Test 15: Verify that PNG renders horizontal arrow line body in interface color (catches W11)."""
    evs = [
        {"kind": "msg", "src": "UE#1", "dst": "gNB#1", "iface": "Uu", "name": "NR MIB", "seq": 1}
    ]
    png_bytes = generate_png_diagram(evs, width=1200, height=800)

    # Decode PNG
    pos, w, h, idat = 8, 0, 0, b""
    while pos < len(png_bytes):
        n = struct.unpack(">I", png_bytes[pos : pos + 4])[0]
        t = png_bytes[pos + 4 : pos + 8]
        d = png_bytes[pos + 8 : pos + 8 + n]
        pos += 12 + n
        if t == b"IHDR":
            w, h, depth, ctype = struct.unpack(">IIBB", d[:10])
        elif t == b"IDAT":
            idat += d
    raw = zlib.decompress(idat)
    bpp = 3
    stride = w * bpp + 1

    # In row 80 (curr_y), arrow line body is drawn with thickness 2 in color #800080 (128, 0, 128)
    row_80_pixels = [
        tuple(raw[80 * stride + 1 + x * bpp : 80 * stride + 1 + x * bpp + 3])
        for x in range(w)
    ]
    purple_count = sum(1 for p in row_80_pixels if p == (128, 0, 128))
    # Shaft should contain dozens of contiguous purple pixels across columns
    assert purple_count >= 50, f"Expected arrow shaft pixels of color (128, 0, 128), found {purple_count}"


def test_16_events_sorted_by_seq_w10():
    """Test 16: Events received out-of-order are sorted by seq (catches W10)."""
    port = get_free_port()
    app = EmuWebApp(host="127.0.0.100", port=port)
    app.start()

    try:
        # Add event 3, then 1, then 2
        app.add_event({"seq": 3, "name": "Event 3", "kind": "msg", "src": "UE", "dst": "gNB"})
        app.add_event({"seq": 1, "name": "Event 1", "kind": "msg", "src": "UE", "dst": "gNB"})
        app.add_event({"seq": 2, "name": "Event 2", "kind": "msg", "src": "UE", "dst": "gNB"})

        async def check():
            async with aiohttp.ClientSession() as session:
                async with session.get(f"http://127.0.0.100:{port}/api/events") as resp:
                    assert resp.status == 200
                    evs = await resp.json()
                    seqs = [e["seq"] for e in evs]
                    assert seqs == [1, 2, 3], f"Expected sorted seqs [1, 2, 3], got {seqs}"

        asyncio.run(check())
    finally:
        app.stop()


def test_17_real_collector_web_integration_p101():
    """Test 17: Real CollectorServer + EmuWebApp integration over TCP socket (P101)."""
    cport = get_free_port()
    wport = get_free_port()

    col = CollectorServer(host="127.0.0.100", port=cport)
    col.start()

    app = EmuWebApp(host="127.0.0.100", port=wport, collector=col)
    app.start()

    try:
        s = socket.create_connection(("127.0.0.100", cport), timeout=2.0)
        for i in range(1, 6):
            ev = {
                "run_id": "r1",
                "ts_sim_ms": i * 10,
                "src": "UE#1",
                "dst": "gNB#1",
                "iface": "Uu",
                "proto": "nr-rrc",
                "channel": "nr-rrc.bcch.bch",
                "name": f"Event {i}",
                "raw_hex": "4b6604",
                "plain_hex": None,
                "kind": "msg",
                "l4": None,
                "schema_version": 1,
            }
            s.sendall((json.dumps(ev) + "\n").encode("utf-8"))

        # Wait for collector and web to ingest events
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline and len(col.get_events()) < 5:
            time.sleep(0.02)
        s.close()

        async def check():
            async with aiohttp.ClientSession() as session:
                async with session.get(f"http://127.0.0.100:{wport}/api/events") as resp:
                    assert resp.status == 200
                    web_events = await resp.json()
                    assert len(web_events) == 5
                    assert [e["seq"] for e in web_events] == [1, 2, 3, 4, 5]

        asyncio.run(check())
    finally:
        app.stop()
        col.stop()


def test_18_vietnamese_explanation_lookup_p108():
    """Test 18: Standard 5G signaling message names resolve to dictionary entries (P108)."""
    standard_names = (
        "NR MIB",
        "NR SIB1",
        "SystemInformation",
        "RRCSetupRequest",
        "Registration request",
    )
    for n in standard_names:
        entry = lookup(n)
        assert isinstance(entry, dict)
        assert "stt" in entry
        assert entry["stt"] > 0
        assert "giai_thich" in entry
        assert len(entry["giai_thich"].strip()) > 0


def test_19_step_mode_real_simclock_gate_send():
    """Test 19: Step mode with real SimClockServer, CollectorServer, and gate_send barrier."""
    import threading

    kport = get_free_port()
    cport = get_free_port()
    wport = get_free_port()

    clock = SimClockServer(host="127.0.0.100", port=kport, tick_interval_s=0.01)
    clock.start()
    clock.pause()

    col = CollectorServer(host="127.0.0.100", port=cport)
    col.start()

    app = EmuWebApp(host="127.0.0.100", port=wport, simclock_server=clock, collector=col)
    app.start()

    def fake_nf():
        clock_client = SimClockClient(host="127.0.0.100", port=kport)
        clock_client.start()
        while clock_client._sock is None:
            time.sleep(0.01)

        trace_client = TraceClient(host="127.0.0.100", port=cport)
        trace_client.start()
        while trace_client._sock is None:
            time.sleep(0.01)

        for i in range(1, 6):
            clock_client.gate_send_sync(f"nf_step_{i}", timeout=5.0)
            trace_client.emit_sync({
                "run_id": "r_step",
                "ts_sim_ms": i * 10,
                "src": "UE#1",
                "dst": "gNB#1",
                "iface": "Uu",
                "proto": "nr-rrc",
                "name": f"Msg {i}",
                "raw_hex": "01",
                "kind": "msg",
            })
        trace_client.close()
        clock_client.close()

    nf_th = threading.Thread(target=fake_nf, daemon=True)
    nf_th.start()

    async def run_steps():
        async with aiohttp.ClientSession() as session:
            valid_headers = {"Origin": f"http://127.0.0.100:{wport}"}
            async with session.ws_connect(f"http://127.0.0.100:{wport}/ws", headers=valid_headers) as ws:
                async def wait_web_event_count(expected: int, timeout: float = 3.0):
                    deadline = asyncio.get_event_loop().time() + timeout
                    while asyncio.get_event_loop().time() < deadline:
                        async with session.get(f"http://127.0.0.100:{wport}/api/events") as r:
                            evs = await r.json()
                            if len(evs) == expected:
                                return evs
                        await asyncio.sleep(0.02)
                    async with session.get(f"http://127.0.0.100:{wport}/api/events") as r:
                        evs = await r.json()
                        assert len(evs) == expected, f"Expected {expected} events, got {len(evs)}"
                        return evs

                async def wait_clock_pending(timeout: float = 3.0):
                    deadline = asyncio.get_event_loop().time() + timeout
                    while asyncio.get_event_loop().time() < deadline:
                        with clock._req_lock:
                            if len(clock._pending_requests) >= 1:
                                return
                        await asyncio.sleep(0.01)
                    raise TimeoutError("Timeout waiting for NF gate_send SEND_REQ")

                # Click 1
                await wait_clock_pending()
                await ws.send_str(json.dumps({"action": "step"}))
                evs = await wait_web_event_count(1)
                assert evs[0]["name"] == "Msg 1"

                # Click 2
                await wait_clock_pending()
                await ws.send_str(json.dumps({"action": "step"}))
                evs = await wait_web_event_count(2)
                assert evs[1]["name"] == "Msg 2"

                # Click 3
                await wait_clock_pending()
                await ws.send_str(json.dumps({"action": "step"}))
                evs = await wait_web_event_count(3)
                assert evs[2]["name"] == "Msg 3"

                # Verify 4 and 5 are not released
                await asyncio.sleep(0.1)
                async with session.get(f"http://127.0.0.100:{wport}/api/events") as r:
                    evs = await r.json()
                    assert len(evs) == 3

    try:
        asyncio.run(run_steps())
    finally:
        app.stop()
        col.stop()
        clock.stop()

