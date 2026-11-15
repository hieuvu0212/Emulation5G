"""Tests for Task T9.3: Procedure Inspector, Timeline Clustering, and Message Detail Analyzer.

Covers:
1. Wireshark-standard Hex Dump formatting and non-printable character replacement.
2. 3GPP Procedure classification and event clustering (Initial Registration, Xn Handover).
3. Decoded tree enrichment with Vietnamese explanations from data/explanations_5g.json.
4. REST endpoints (/api/procedures, /api/events/{seq}/inspect) and mini diagram SVG/PNG export.
"""

import asyncio
import json
from pathlib import Path
import socket
from typing import Any, Dict, List

import aiohttp
import pytest

from emu5g.web.app import EmuWebApp
from emu5g.web.inspector import (
    ProcedureClassifier,
    enrich_decode_tree,
    format_hex_dump,
)


def get_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.100", 0))
        return s.getsockname()[1]


def test_1_hex_dump_formatting_and_xss_safety():
    """Test 1: Verify 16-byte canonical Wireshark-style hex dump formatting and safety."""
    # 1. 24-byte sample data with both ASCII and control characters
    sample_bytes = b"Hello, 5G World!\x00\x01\x02\x03\x7e\x7f\x80\xff"
    dump_text = format_hex_dump(sample_bytes)

    lines = dump_text.splitlines()
    assert len(lines) == 2, f"Expected 2 lines for 24 bytes, got {len(lines)}"

    # First line: offset 0000, 16 bytes
    assert lines[0].startswith("0000  ")
    assert "48 65 6c 6c 6f 2c 20 35" in lines[0]  # "Hello, 5"
    assert "|Hello, 5G World!|" in lines[0]

    # Second line: offset 0010, remaining 8 bytes, non-printable replaced by '.'
    assert lines[1].startswith("0010  ")
    assert lines[1].rstrip().endswith("|....~...|")

    # 2. String hex input with formatting variations
    hex_str = "7e:00:41:79 00 0d 01 02"
    dump_from_str = format_hex_dump(hex_str)
    assert "0000  " in dump_from_str
    assert "7e 00 41 79" in dump_from_str

    # 3. Invalid hex input returns safe error string without crashing
    bad_dump = format_hex_dump("ZZ_INVALID_HEX_$$")
    assert "Invalid hex" in bad_dump or bad_dump == ""


def test_2_procedure_classification_and_clustering():
    """Test 2: Event stream is clustered into distinct 3GPP signaling procedures."""
    classifier = ProcedureClassifier()

    sample_events: List[Dict[str, Any]] = [
        # Procedure 1: Initial Registration
        {"seq": 1, "timestamp": 100.0, "name": "RegistrationRequest", "src": "UE#1", "dst": "gNB#1", "ue_id": "ue_test_1"},
        {"seq": 2, "timestamp": 100.2, "name": "AuthenticationRequest", "src": "gNB#1", "dst": "UE#1", "ue_id": "ue_test_1"},
        {"seq": 3, "timestamp": 100.3, "name": "AuthenticationResponse", "src": "UE#1", "dst": "gNB#1", "ue_id": "ue_test_1"},
        {"seq": 4, "timestamp": 100.5, "name": "SecurityModeCommand", "src": "gNB#1", "dst": "UE#1", "ue_id": "ue_test_1"},
        {"seq": 5, "timestamp": 100.6, "name": "SecurityModeComplete", "src": "UE#1", "dst": "gNB#1", "ue_id": "ue_test_1"},
        {"seq": 6, "timestamp": 101.0, "name": "RegistrationAccept", "src": "gNB#1", "dst": "UE#1", "ue_id": "ue_test_1"},
        {"seq": 7, "timestamp": 101.1, "name": "RegistrationComplete", "src": "UE#1", "dst": "gNB#1", "ue_id": "ue_test_1"},

        # Procedure 2: Xn Handover
        {"seq": 8, "timestamp": 105.0, "name": "MeasurementReport (A3)", "src": "UE#1", "dst": "gNB#1", "ue_id": "ue_test_1"},
        {"seq": 9, "timestamp": 105.1, "name": "HandoverRequest", "src": "gNB#1", "dst": "gNB#2", "ue_id": "ue_test_1"},
        {"seq": 10, "timestamp": 105.2, "name": "HandoverRequestAcknowledge", "src": "gNB#2", "dst": "gNB#1", "ue_id": "ue_test_1"},
        {"seq": 11, "timestamp": 105.3, "name": "RRCReconfiguration (Handover)", "src": "gNB#1", "dst": "UE#1", "ue_id": "ue_test_1"},
        {"seq": 12, "timestamp": 105.4, "name": "SNStatusTransfer", "src": "gNB#1", "dst": "gNB#2", "ue_id": "ue_test_1"},
        {"seq": 13, "timestamp": 105.5, "name": "PathSwitchRequest", "src": "gNB#2", "dst": "AMF", "ue_id": "ue_test_1"},
        {"seq": 14, "timestamp": 105.6, "name": "PathSwitchRequestAcknowledge", "src": "AMF", "dst": "gNB#2", "ue_id": "ue_test_1"},
        {"seq": 15, "timestamp": 105.7, "name": "UEContextRelease", "src": "gNB#2", "dst": "gNB#1", "ue_id": "ue_test_1"},
    ]

    procs = classifier.classify_events(sample_events)
    assert len(procs) == 2, f"Expected 2 procedures, got {len(procs)}"

    # Check Procedure 1
    p1 = procs[0]
    assert p1.name == "Initial Registration"
    assert p1.status == "SUCCESS"
    assert p1.ue_id == "ue_test_1"
    assert len(p1.events) == 7
    assert p1.start_time == 100.0
    assert p1.end_time == 101.1

    # Check Procedure 2
    p2 = procs[1]
    assert p2.name == "Xn-based Handover"
    assert p2.status == "SUCCESS"
    assert p2.ue_id == "ue_test_1"
    assert len(p2.events) == 8
    assert p2.start_time == 105.0
    assert p2.end_time == 105.7


def test_3_decode_tree_and_vietnamese_enrichment():
    """Test 3: Decode tree nodes enriched with Vietnamese explanations from dictionary."""
    mock_tree = {
        "5GMM Header": {
            "Protocol Discriminator": "5GS Mobility Management",
            "Security Header Type": "Plain NAS message",
            "Message Type": "Registration Request",
        },
        "5GS Registration Type": {
            "Follow-on Request": "No follow-on request pending",
            "Registration Type": "Initial Registration",
        },
        "5GS Mobile Identity": {
            "Type": "SUCI",
            "MCC": "001",
            "MNC": "01",
            "Routing Indicator": "0000",
        },
    }

    enriched = enrich_decode_tree(
        tree=mock_tree,
        msg_name="Registration Request",
        interface="N1",
        protocol="NAS-5GS",
    )

    assert enriched["message_name"] == "Registration Request"
    assert len(enriched["explanation_vi"]) > 0, "Expected non-empty Vietnamese explanation for Registration Request"
    assert "Đăng ký" in enriched["explanation_vi"] or "đăng ký" in enriched["explanation_vi"].lower()

    # Verify structured tree
    tree = enriched["tree"]
    assert "5GMM Header" in tree
    assert "5GS Mobile Identity" in tree


def test_4_rest_api_and_mini_sequence_diagram_export():
    """Test 4: Verify REST inspection endpoints and mini sequence diagram SVG/PNG export."""
    port = get_free_port()
    app = EmuWebApp(host="127.0.0.100", port=port)
    app.start()

    # Populate app with realistic events
    app.add_event({
        "seq": 1,
        "timestamp": 12.0,
        "name": "RegistrationRequest",
        "interface": "N1",
        "protocol": "NAS-5GS",
        "src": "UE#1",
        "dst": "gNB#1",
        "ue_id": "ue_test_api",
        "raw_hex": "7e004179000d0102030405060708090a",
        "decode_tree": {"Msg": "RegistrationRequest", "Type": "Initial Registration"},
    })
    app.add_event({
        "seq": 2,
        "timestamp": 12.5,
        "name": "RegistrationAccept",
        "interface": "N1",
        "protocol": "NAS-5GS",
        "src": "gNB#1",
        "dst": "UE#1",
        "ue_id": "ue_test_api",
        "raw_hex": "7e00420102030405",
        "decode_tree": {"Msg": "RegistrationAccept", "5G-GUTI": "001010000000001"},
    })

    async def check():
        async with aiohttp.ClientSession() as session:
            headers = {"Origin": f"http://127.0.0.100:{port}"}

            # 1. GET /api/procedures
            async with session.get(f"http://127.0.0.100:{port}/api/procedures", headers=headers) as resp:
                assert resp.status == 200
                procs = await resp.json()
                assert len(procs) >= 1
                proc_id = procs[0]["id"]
                assert procs[0]["name"] == "Initial Registration"

            # 2. GET /api/procedures/{id}
            async with session.get(f"http://127.0.0.100:{port}/api/procedures/{proc_id}", headers=headers) as resp:
                assert resp.status == 200
                detail = await resp.json()
                assert detail["id"] == proc_id
                assert len(detail["events"]) == 2

            # 3. GET /api/procedures/{id}/svg
            async with session.get(f"http://127.0.0.100:{port}/api/procedures/{proc_id}/svg", headers=headers) as resp:
                assert resp.status == 200
                assert resp.headers["Content-Type"].startswith("image/svg+xml")
                svg_text = await resp.text()
                assert "<svg" in svg_text
                assert "</svg>" in svg_text
                assert "UE" in svg_text
                assert "gNB" in svg_text

            # 4. GET /api/procedures/{id}/png
            async with session.get(f"http://127.0.0.100:{port}/api/procedures/{proc_id}/png", headers=headers) as resp:
                assert resp.status == 200
                assert resp.headers["Content-Type"].startswith("image/png")
                png_bytes = await resp.read()
                # ISO/IEC 15948:2004 standard PNG header signature
                assert png_bytes[:8] == b"\x89PNG\r\n\x1a\n"
                assert len(png_bytes) > 1000

            # 5. GET /api/events/{seq}/inspect
            async with session.get(f"http://127.0.0.100:{port}/api/events/1/inspect", headers=headers) as resp:
                assert resp.status == 200
                inspect_data = await resp.json()
                assert "hex_dump" in inspect_data
                assert "0000  " in inspect_data["hex_dump"]
                assert "decode_tree" in inspect_data
                assert "explanation_vi" in inspect_data
                assert len(inspect_data["explanation_vi"]) > 0

    try:
        asyncio.run(check())
    finally:
        app.stop()
