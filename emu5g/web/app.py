"""Emu5G Web Dashboard and Real-time Step Control Server (Task T0.3b).

Features:
- Binds exclusively to loopback addresses (127.0.0.0/8, default 127.0.0.100:8080).
- Sequence diagram visualization with technical graphics standards:
    Times New Roman font, white background, interface color coding:
    Uu: Purple (#800080), N2: Blue (#0066CC), SBI: Green (#2E8B57), N3/N4: Orange (#FF8C00).
- Real-time WebSocket connection with strict Origin header validation.
- Message Inspector Panel: Name, Interface, Protocol, Decode Tree, Raw Hex, Vietnamese explanation.
- Step Control: Coordinates with SimClockServer and Collector gate_send barrier via GRANT.
- Export functions: Self-generated SVG and pure-Python PNG >= 1200x800 px.
- XSS Sanitization: All strings escaped before insertion into HTML/SVG.
"""

import asyncio
import html
import inspect
import ipaddress
import json
import logging
import os
from pathlib import Path
import socket
import struct
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Set, Tuple, Union
import zlib

import aiohttp
from aiohttp import web

from emu5g.dictionary.lookup import lookup, lookup_event
from emu5g.web.inspector import ProcedureClassifier, enrich_decode_tree, format_hex_dump
from emu5g.web.world import SimulationWorld

logger = logging.getLogger(__name__)

STATIC_DIR = Path(__file__).parent / "static"
MAX_WS_FRAME_SIZE = 65536  # 64 KiB frame limit

IFACE_COLORS = {
    "uu": "#800080",      # Purple
    "n2": "#0066CC",      # Blue
    "sbi": "#2E8B57",     # Green
    "namf": "#2E8B57",
    "nsmf": "#2E8B57",
    "npcf": "#2E8B57",
    "nudm": "#2E8B57",
    "n3": "#FF8C00",      # Orange
    "n4": "#FF8C00",
    "s6a": "#0066CC",
    "s11": "#FF8C00",
    "s1-u": "#FF8C00",
    "s1-mme": "#0066CC",
}


def is_loopback(host: str) -> bool:
    """Validate whether host is a loopback address."""
    if host in ("localhost", "127.0.0.1", "127.0.0.100"):
        return True
    try:
        ip = ipaddress.ip_address(host)
        return ip.is_loopback
    except ValueError:
        return False


def escape_text(val: Any) -> str:
    """Sanitize string for HTML/SVG insertion to prevent XSS attacks."""
    if val is None:
        return ""
    return html.escape(str(val), quote=True)


def get_iface_color(iface: str) -> str:
    """Return color hex code based on interface name per TASKS.md."""
    if not iface:
        return "#444444"
    norm = iface.strip().lower()
    for prefix, color in IFACE_COLORS.items():
        if norm.startswith(prefix):
            return color
    return "#333333"


def extract_diagram_entities(events: List[Dict[str, Any]]) -> List[str]:
    """Extract ordered unique entities dynamically from trace events."""
    entities: List[str] = []

    def norm_entity(s: str) -> str:
        if not s:
            return "Air"
        s = s.strip()
        if s.lower() in ("broadcast", "air"):
            return "Air"
        if "#" in s:
            base = s.split("#")[0]
            if base in ("gNB", "UE", "eNB"):
                return base
        return s

    for ev in events:
        s = norm_entity(ev.get("src", ""))
        d = norm_entity(ev.get("dst", ""))
        for ent in (s, d):
            if ent and ent not in entities:
                entities.append(ent)

    if not entities:
        return ["UE", "gNB", "AMF", "SMF", "UPF", "Air"]
    return entities


def generate_svg_diagram(
    events: List[Dict[str, Any]],
    width: int = 1200,
    min_height: int = 800,
) -> str:
    """Generate SVG document representing the sequence diagram.

    All labels and text attributes are escaped with escape_text to prevent XSS.
    Columns are dynamically constructed from src and dst entities.
    """
    entities = extract_diagram_entities(events)
    num_entities = len(entities)

    row_height = 50
    header_height = 80
    total_height = max(min_height, header_height + len(events) * row_height + 60)

    # Compute horizontal coordinate for each entity
    entity_x = {}
    col_width = width / (num_entities + 1)
    for i, entity in enumerate(entities):
        entity_x[entity] = int((i + 1) * col_width)

    lines = []
    lines.append(f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{total_height}" viewBox="0 0 {width} {total_height}">')
    lines.append('<defs>')
    lines.append('  <style>')
    lines.append('    text { font-family: "Times New Roman", Times, serif; }')
    lines.append('    .lifeline-title { font-size: 15px; font-weight: bold; fill: #111111; text-anchor: middle; }')
    lines.append('    .lifeline-bar { stroke: #999999; stroke-width: 1.5; stroke-dasharray: 4,4; }')
    lines.append('    .msg-label { font-size: 13px; font-family: "Times New Roman", Times, serif; font-weight: 500; }')
    lines.append('    .calc-box { fill: #FFF9E6; stroke: #D4A017; stroke-width: 1; rx: 3; }')
    lines.append('    .state-box { fill: #E6F3FF; stroke: #0066CC; stroke-width: 1; rx: 3; }')
    lines.append('  </style>')
    # Arrowhead markers for interface colors
    for color_name, color_hex in [("purple", "#800080"), ("blue", "#0066CC"), ("green", "#2E8B57"), ("orange", "#FF8C00"), ("gray", "#333333")]:
        lines.append(f'  <marker id="arrow-{color_name}" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">')
        lines.append(f'    <path d="M 0 1 L 10 5 L 0 9 z" fill="{color_hex}" />')
        lines.append('  </marker>')
    lines.append('</defs>')

    # Background
    lines.append(f'<rect width="{width}" height="{total_height}" fill="#FFFFFF" />')

    # Draw Lifeline Headers and Vertical Lines
    for entity, x in entity_x.items():
        # Lifeline box
        lines.append(f'<rect x="{x - 45}" y="20" width="90" height="32" rx="4" fill="#F4F4F4" stroke="#666666" stroke-width="1.2" />')
        lines.append(f'<text x="{x}" y="41" class="lifeline-title">{escape_text(entity)}</text>')
        # Lifeline vertical line
        lines.append(f'<line x1="{x}" y1="52" x2="{x}" y2="{total_height - 30}" class="lifeline-bar" />')

    # Draw Events
    curr_y = header_height
    for ev in events:
        kind = ev.get("kind", "msg")
        src_raw = ev.get("src", "UE")
        dst_raw = ev.get("dst", "gNB")
        name = escape_text(ev.get("name", "Message"))
        iface = ev.get("iface", "")
        color = get_iface_color(iface)

        # Map color to marker name
        marker = "gray"
        if color == "#800080":
            marker = "purple"
        elif color == "#0066CC":
            marker = "blue"
        elif color == "#2E8B57":
            marker = "green"
        elif color == "#FF8C00":
            marker = "orange"

        def norm_entity(s: str) -> str:
            if not s:
                return "Air"
            s = s.strip()
            if s.lower() in ("broadcast", "air"):
                return "Air"
            if "#" in s:
                base = s.split("#")[0]
                if base in ("gNB", "UE", "eNB"):
                    return base
            return s

        src = norm_entity(src_raw)
        dst = norm_entity(dst_raw)
        x1 = entity_x.get(src, int(col_width))
        x2 = entity_x.get(dst, int(col_width * 2))

        if kind == "msg":
            # Horizontal arrow from src to dst
            lines.append(f'<line x1="{x1}" y1="{curr_y}" x2="{x2}" y2="{curr_y}" stroke="{color}" stroke-width="1.8" marker-end="url(#arrow-{marker})" />')
            mid_x = (x1 + x2) / 2
            lines.append(f'<text x="{mid_x}" y="{curr_y - 6}" text-anchor="middle" fill="{color}" class="msg-label">{name}</text>')
        elif kind == "calc":
            # Calculation box note next to src
            calc_w = 220
            calc_x = max(10, min(width - calc_w - 10, x1 + 10 if x1 < width / 2 else x1 - calc_w - 10))
            lines.append(f'<rect x="{calc_x}" y="{curr_y - 12}" width="{calc_w}" height="24" class="calc-box" />')
            lines.append(f'<text x="{calc_x + 8}" y="{curr_y + 4}" fill="#7A5200" class="msg-label">[Calc] {name}</text>')
        elif kind == "state":
            # State transition note
            state_val = escape_text(ev.get("state", ""))
            box_w = 200
            box_x = max(10, min(width - box_w - 10, x1 - 100))
            lines.append(f'<rect x="{box_x}" y="{curr_y - 12}" width="{box_w}" height="24" class="state-box" />')
            lines.append(f'<text x="{box_x + 8}" y="{curr_y + 4}" fill="#004C99" class="msg-label">State: {state_val}</text>')

        curr_y += row_height

    lines.append('</svg>')
    return "\n".join(lines)


def generate_png_diagram(
    events: Optional[List[Dict[str, Any]]] = None,
    width: int = 1200,
    height: int = 800,
) -> bytes:
    """Generate pure-Python PNG raster image >= 1200x800 px conforming to ISO/IEC 15948:2004.

    Zero external C library or Pillow dependencies.
    Renders actual lifelines and colored message arrows corresponding to events.
    """
    ev_list = list(events or [])
    entities = extract_diagram_entities(ev_list)
    num_entities = len(entities)

    row_height = 40
    header_height = 80
    needed_height = header_height + len(ev_list) * row_height + 60
    w = max(1200, width)
    h = max(800, height, needed_height)

    # 24-bit RGB raster: 3 bytes per pixel
    # Initialize white background (255, 255, 255) with filter byte 0 per row
    row_stride = w * 3 + 1
    raw_data = bytearray(h * row_stride)
    for y in range(h):
        offset = y * row_stride
        raw_data[offset] = 0  # Filter type 0 (None)
        raw_data[offset + 1 : offset + row_stride] = b"\xFF" * (w * 3)

    # Calculate column X positions
    col_width = w / (num_entities + 1)
    entity_x = {ent: int((i + 1) * col_width) for i, ent in enumerate(entities)}

    # Helper to set pixel color at (px, py)
    def set_pixel(px: int, py: int, r: int, g: int, b: int) -> None:
        if 0 <= px < w and 0 <= py < h:
            idx = py * row_stride + 1 + px * 3
            raw_data[idx] = r
            raw_data[idx + 1] = g
            raw_data[idx + 2] = b

    # Helper to parse hex color "#RRGGBB"
    def parse_hex_color(color_hex: str) -> Tuple[int, int, int]:
        c = color_hex.lstrip("#")
        if len(c) == 6:
            return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)
        return 50, 50, 50

    # Draw lifelines (vertical bars in soft gray 180, 180, 180)
    for ent, lx in entity_x.items():
        for py in range(60, h - 40):
            set_pixel(lx, py, 180, 180, 180)

    # Draw message arrows
    curr_y = header_height
    for ev in ev_list:
        kind = ev.get("kind", "msg")
        src_raw = ev.get("src", "UE")
        dst_raw = ev.get("dst", "gNB")
        iface = ev.get("iface", "")
        color_hex = get_iface_color(iface)
        r, g, b = parse_hex_color(color_hex)

        def norm_entity(s: str) -> str:
            if not s:
                return "Air"
            s = s.strip()
            if s.lower() in ("broadcast", "air"):
                return "Air"
            if "#" in s:
                base = s.split("#")[0]
                if base in ("gNB", "UE", "eNB"):
                    return base
            return s

        src = norm_entity(src_raw)
        dst = norm_entity(dst_raw)
        x1 = entity_x.get(src, int(col_width))
        x2 = entity_x.get(dst, int(col_width * 2))

        if kind == "msg":
            # Draw horizontal arrow line with thickness 2 px
            min_x, max_x = min(x1, x2), max(x1, x2)
            for px in range(min_x, max_x + 1):
                set_pixel(px, curr_y, r, g, b)
                set_pixel(px, curr_y + 1, r, g, b)
            # Arrowhead: small 4x4 triangle at x2
            direction = 1 if x2 >= x1 else -1
            for d in range(6):
                for dy in range(-d, d + 1):
                    set_pixel(x2 - direction * d, curr_y + dy, r, g, b)

        elif kind in ("calc", "state"):
            box_x = max(10, min(w - 110, x1))
            for px in range(box_x, box_x + 100):
                for py in range(curr_y - 8, curr_y + 8):
                    set_pixel(px, py, 230, 240, 255 if kind == "state" else 210)

        curr_y += row_height

    compressed = zlib.compress(bytes(raw_data), level=6)

    def make_chunk(tag: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + make_chunk(b"IHDR", ihdr)
        + make_chunk(b"IDAT", compressed)
        + make_chunk(b"IEND", b"")
    )


class StepController:
    """Coordinates step-by-step execution with SimClockServer and Collector (PLAN §6.2).

    In step mode, when NF sends SEND_REQ to gate_send, execution pauses until
    a GRANT is issued (via SimClockServer.grant()).
    """

    def __init__(
        self,
        simclock_server: Optional[Any] = None,
        collector: Optional[Any] = None,
        mock_events: Optional[List[Dict[str, Any]]] = None,
        on_event_released: Optional[Callable[[Dict[str, Any]], None]] = None,
    ):
        self.simclock_server = simclock_server
        self.collector = collector
        self._pending_events: List[Dict[str, Any]] = list(mock_events or [])
        self._released_events: List[Dict[str, Any]] = []
        self._on_event_released = on_event_released
        self._lock = threading.Lock()

    def set_pending_events(self, events: List[Dict[str, Any]]) -> None:
        with self._lock:
            self._pending_events = list(events)
            self._released_events.clear()

    def step(self, delta_ms: Optional[int] = None) -> None:
        """Advance one signaling message step or advance virtual clock (PLAN §6.2)."""
        if self.simclock_server:
            try:
                self.simclock_server.grant()
                if delta_ms is not None and hasattr(self.simclock_server, "advance_by"):
                    self.simclock_server.advance_by(delta_ms)
            except Exception as e:
                logger.debug(f"SimClock grant/step called: {e}")

        if self._pending_events:
            with self._lock:
                released = []
                while self._pending_events:
                    ev = self._pending_events.pop(0)
                    released.append(ev)
                    self._released_events.append(ev)
                    if ev.get("kind") == "msg":
                        break

            if self._on_event_released:
                for ev in released:
                    self._on_event_released(ev)

    def pause(self) -> None:
        """Pause virtual clock execution."""
        if self.simclock_server:
            try:
                self.simclock_server.pause()
            except Exception as e:
                logger.debug(f"SimClock pause called: {e}")

    def run(self) -> None:
        """Resume continuous virtual clock execution."""
        if self.simclock_server:
            try:
                self.simclock_server.resume()
            except Exception as e:
                logger.debug(f"SimClock resume called: {e}")

    def get_released_events(self) -> List[Dict[str, Any]]:
        with self._lock:
            return list(self._released_events)

    def get_released_msg_count(self) -> int:
        with self._lock:
            return sum(1 for e in self._released_events if e.get("kind") == "msg")


class EmuWebApp:
    """Async web server for Emu5G visualization dashboard and step control."""

    def __init__(
        self,
        host: str = "127.0.0.100",
        port: int = 8080,
        simclock_server: Optional[Any] = None,
        collector: Optional[Any] = None,
        mock_events: Optional[List[Dict[str, Any]]] = None,
        air_client: Optional[Any] = None,
        subscribers_file: Optional[Union[str, Path]] = None,
        on_cell_added: Optional[Callable[[Any], Any]] = None,
        on_ue_added: Optional[Callable[[Any], Any]] = None,
        init_default_cells: bool = True,
        enable_live_nodes: bool = False,
        air_host: str = "127.0.0.1",
        air_port: Optional[int] = None,
        amf_ip: str = "127.0.0.5",
        amf_port: Optional[int] = None,
        clock: Optional[Any] = None,
        trace_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
        xn_ports: Optional[Dict[int, int]] = None,
        auto_connect_ue: bool = True,
        world: Optional[SimulationWorld] = None,
        allow_public_bind: bool = False,
    ):
        # Security: Bind exclusively to loopback addresses unless explicitly opted in for cloud deployment
        if not allow_public_bind and not is_loopback(host):
            raise ValueError(
                f"Binding to non-loopback address '{host}' is prohibited for security. "
                "Only loopback addresses (127.0.0.0/8) are permitted."
            )

        self.host = host
        self.port = port
        self.allow_public_bind = allow_public_bind
        self.simclock_server = simclock_server
        self.collector = collector

        self.events: List[Dict[str, Any]] = []
        self._events_lock = threading.Lock()
        self._ws_clients: Set[web.WebSocketResponse] = set()
        self._ws_lock = threading.Lock()

        self._live_nodes_enabled = bool(enable_live_nodes or air_port is not None or amf_port is not None)
        self._air_host = air_host
        self._air_port = air_port if air_port is not None else 38400
        self._amf_ip = amf_ip
        self._amf_port = amf_port if amf_port is not None else 38412
        self._clock = clock
        self._trace_callback = trace_callback
        self._subscribers_path = str(subscribers_file) if subscribers_file is not None else "data/subscribers.yaml"
        self._xn_ports: Dict[int, int] = dict(xn_ports or {})
        self._auto_connect_ue = auto_connect_ue
        self._next_preamble = 16
        self._live_gnbs: Dict[int, Dict[str, Any]] = {}
        self._live_ues: Dict[str, Dict[str, Any]] = {}
        self._live_nodes_lock = threading.Lock()

        use_default_cell_hook = self._live_nodes_enabled and on_cell_added is None
        use_default_ue_hook = self._live_nodes_enabled and on_ue_added is None

        self.step_controller = StepController(
            simclock_server=simclock_server,
            collector=collector,
            mock_events=mock_events,
            on_event_released=self.add_event,
        )

        # Defer attaching default async cell hook until after init_default_cells
        # so __init__ never spawns an unawaited coroutine before the loop starts.
        if world is not None:
            self.world = world
        else:
            self.world = SimulationWorld(
                air_client=air_client,
                on_ue_position_changed=self._on_ue_position_changed,
                subscribers_file=subscribers_file,
                on_cell_added=None if use_default_cell_hook else on_cell_added,
                on_ue_added=self._default_on_ue_added if use_default_ue_hook else on_ue_added,
                init_default_cells=init_default_cells,
            )
        if use_default_cell_hook:
            self.world.on_cell_added = self._default_on_cell_added
        if self.world.on_ue_position_changed is None:
            self.world.on_ue_position_changed = self._on_ue_position_changed
        if getattr(self.world, "on_mdt_recorded", None) is None:
            self.world.on_mdt_recorded = self._on_mdt_recorded
        self.classifier = ProcedureClassifier()

        self.app = web.Application()
        self._setup_routes()

        self._runner: Optional[web.AppRunner] = None
        self._site: Optional[web.TCPSite] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._thread: Optional[threading.Thread] = None

    def _setup_routes(self) -> None:
        self.app.router.add_get("/", self.handle_index)
        self.app.router.add_get("/ws", self.handle_ws)
        self.app.router.add_get("/export/svg", self.handle_export_svg)
        self.app.router.add_get("/export/png", self.handle_export_png)
        self.app.router.add_get("/api/events", self.handle_api_events)
        # Simulation World & Spatial APIs (Task T9.1)
        self.app.router.add_get("/api/world", self.handle_api_world_get)
        self.app.router.add_post("/api/world/cells", self.handle_api_cell_add)
        self.app.router.add_put("/api/world/cells/{id}", self.handle_api_cell_update)
        self.app.router.add_delete("/api/world/cells/{id}", self.handle_api_cell_delete)
        self.app.router.add_post("/api/world/ues", self.handle_api_ue_add)
        self.app.router.add_put("/api/world/ues/{id}/position", self.handle_api_ue_position)
        self.app.router.add_put("/api/world/ues/{id}/motion", self.handle_api_ue_motion)
        self.app.router.add_put("/api/world/ues/{id}/mode", self.handle_api_ue_mode)
        self.app.router.add_delete("/api/world/ues/{id}", self.handle_api_ue_delete)
        self.app.router.add_post("/api/world/clock/run", self.handle_api_clock_run)
        self.app.router.add_post("/api/world/clock/pause", self.handle_api_clock_pause)
        self.app.router.add_post("/api/world/clock/step", self.handle_api_clock_step)
        self.app.router.add_get("/api/world/rsrp_map", self.handle_api_rsrp_map)
        self.app.router.add_get("/api/world/mdt_logs", self.handle_api_mdt_logs)
        self.app.router.add_get("/api/procedures", self.handle_api_procedures)
        self.app.router.add_get("/api/procedures/{id}", self.handle_api_procedure_detail)
        self.app.router.add_get("/api/procedures/{id}/svg", self.handle_api_procedure_svg)
        self.app.router.add_get("/api/procedures/{id}/png", self.handle_api_procedure_png)
        self.app.router.add_get("/api/events/{seq}/inspect", self.handle_api_event_inspect)
        if STATIC_DIR.exists():
            self.app.router.add_static("/static", str(STATIC_DIR))

    def add_event(self, ev: Dict[str, Any]) -> None:
        """Record a trace event, order by seq, and enrich with Vietnamese explanation."""
        enriched = dict(ev)
        name = enriched.get("name", "")
        if "explanation" not in enriched and "giai_thich" not in enriched:
            dict_entry = lookup_event(enriched)
            if dict_entry:
                enriched["explanation"] = dict_entry.get("giai_thich", "")
                enriched["stt"] = dict_entry.get("stt")
                enriched["dict_name"] = dict_entry.get("ten", "")
            else:
                enriched["explanation"] = f"Chưa có mục từ điển cho {name}"

        with self._events_lock:
            if enriched.get("seq") is None:
                enriched["seq"] = len(self.events) + 1
            seq = enriched.get("seq")
            if any(e.get("seq") == seq for e in self.events):
                seq = max((e.get("seq", 0) for e in self.events), default=0) + 1
                enriched["seq"] = seq
            self.events.append(enriched)
            self.events.sort(key=lambda x: x.get("seq", 0))

        # Notify active WebSocket clients
        msg_json = json.dumps({"type": "event", "event": enriched})
        with self._ws_lock:
            clients = list(self._ws_clients)
        for ws in clients:
            if not ws.closed and self._loop and self._loop.is_running():
                asyncio.run_coroutine_threadsafe(self._safe_ws_send(ws, msg_json), self._loop)

    async def _safe_ws_send(self, ws: web.WebSocketResponse, data: str) -> None:
        try:
            if not ws.closed:
                await ws.send_str(data)
        except Exception as e:
            logger.debug(f"Failed to send to WS client: {e}")

    async def handle_index(self, request: web.Request) -> web.Response:
        """Serve index.html."""
        index_file = STATIC_DIR / "index.html"
        if index_file.exists():
            return web.FileResponse(index_file)
        return web.Response(text="Emu5G Web Dashboard", content_type="text/html")

    async def handle_export_svg(self, request: web.Request) -> web.Response:
        """Export sequence diagram as SVG."""
        with self._events_lock:
            events_copy = list(self.events)
        svg_str = generate_svg_diagram(events_copy, width=1200)
        return web.Response(
            text=svg_str,
            content_type="image/svg+xml",
            headers={"Content-Disposition": 'attachment; filename="emu5g_sequence.svg"'},
        )

    async def handle_export_png(self, request: web.Request) -> web.Response:
        """Export sequence diagram as PNG raster image."""
        with self._events_lock:
            events_copy = list(self.events)
        png_bytes = generate_png_diagram(events_copy, width=1200, height=800)
        return web.Response(
            body=png_bytes,
            content_type="image/png",
            headers={"Content-Disposition": 'attachment; filename="emu5g_sequence.png"'},
        )

    async def handle_api_events(self, request: web.Request) -> web.Response:
        """Return events JSON."""
        with self._events_lock:
            events_copy = list(self.events)
        return web.json_response(events_copy)

    async def handle_ws(self, request: web.Request) -> web.WebSocketResponse:
        """Handle WebSocket connections with strict Origin validation."""
        origin = request.headers.get("Origin")
        if not origin:
            logger.warning("Rejecting WS connection missing Origin header")
            raise web.HTTPForbidden(text="Forbidden: Missing Origin header")

        allowed_origins = {
            f"http://{self.host}:{self.port}",
        }
        if self.allow_public_bind and request.host:
            allowed_origins.add(f"http://{request.host}")
            allowed_origins.add(f"https://{request.host}")
        if origin not in allowed_origins:
            logger.warning(f"Rejecting WS connection from unauthorized Origin: {origin}")
            raise web.HTTPForbidden(text="Forbidden: Origin not permitted")

        ws = web.WebSocketResponse(max_msg_size=MAX_WS_FRAME_SIZE)
        await ws.prepare(request)

        with self._ws_lock:
            self._ws_clients.add(ws)

        # Send existing events to newly connected client ordered by seq
        with self._events_lock:
            events_snapshot = list(self.events)
        if events_snapshot:
            await ws.send_str(json.dumps({"type": "events", "events": events_snapshot}))


        try:
            async for msg in ws:
                if msg.type == aiohttp.WSMsgType.TEXT:
                    try:
                        data = json.loads(msg.data)
                    except json.JSONDecodeError:
                        logger.warning(f"Malformed JSON from WS client: {msg.data[:100]}")
                        continue

                    if not isinstance(data, dict):
                        logger.warning(f"Non-dict WS payload: {data}")
                        continue

                    action = data.get("action")
                    loop = asyncio.get_running_loop()
                    if action == "step":
                        await loop.run_in_executor(None, self.step_controller.step, data.get("delta_ms"))
                    elif action == "pause":
                        await loop.run_in_executor(None, self.step_controller.pause)
                    elif action == "run":
                        await loop.run_in_executor(None, self.step_controller.run)
                    elif action == "get_world":
                        world_snapshot = self.world.get_state()
                        mdt_logs = self.world.get_mdt_logs() if hasattr(self.world, "get_mdt_logs") else []
                        await ws.send_str(json.dumps({"type": "world", "world": world_snapshot, "mdt_logs": mdt_logs}))
                    elif action == "update_ue_position":
                        ue_id = data.get("ue_id")
                        pos = data.get("pos")
                        if ue_id and pos and len(pos) >= 2:
                            await loop.run_in_executor(None, self.world.update_ue_position, ue_id, pos[0], pos[1])
                    elif action == "set_ue_velocity":
                        ue_id = data.get("ue_id")
                        vel = data.get("velocity")
                        if ue_id and vel and len(vel) >= 2:
                            await loop.run_in_executor(None, self.world.update_ue_motion, ue_id, tuple(vel))
                    elif action == "add_cell":
                        cell_data = data.get("cell") or data
                        cell = self.world.add_cell(cell_data)
                        hook_task = getattr(cell, "_on_added_task", None)
                        if hook_task and (inspect.isawaitable(hook_task) or asyncio.iscoroutine(hook_task)):
                            await hook_task
                        self._broadcast_ws({"type": "cell_added", "cell": cell.to_dict()})
                    elif action == "add_ue":
                        ue_data = data.get("ue") or data
                        ue = self.world.add_ue(ue_data)
                        hook_task = getattr(ue, "_on_added_task", None)
                        if hook_task and (inspect.isawaitable(hook_task) or asyncio.iscoroutine(hook_task)):
                            await hook_task
                        self._broadcast_ws({"type": "ue_added", "ue": ue.to_dict()})
                    else:
                        logger.warning(f"Unknown WS action: {action!r}")
                elif msg.type == aiohttp.WSMsgType.ERROR:
                    logger.debug(f"WS error: {ws.exception()}")
        finally:
            with self._ws_lock:
                self._ws_clients.discard(ws)

        return ws


    def _check_origin(self, request: web.Request) -> None:
        """Validate Origin header against permitted loopback origins."""
        origin = request.headers.get("Origin")
        if not origin:
            return
        allowed_origins = {
            f"http://{self.host}:{self.port}",
        }
        if self.allow_public_bind and request.host:
            allowed_origins.add(f"http://{request.host}")
            allowed_origins.add(f"https://{request.host}")
        if origin not in allowed_origins:
            logger.warning(f"Rejecting request from unauthorized Origin: {origin}")
            raise web.HTTPForbidden(text="Forbidden: Origin not permitted")

    def _on_mdt_recorded(self, entry: Dict[str, Any]) -> None:
        """Broadcast new MDT measurement record over active WebSockets."""
        self._broadcast_ws({"type": "mdt_record", "mdt_record": entry})

    def _on_ue_position_changed(self, ue_id: str, pos: Tuple[float, float]) -> None:
        """Callback from SimulationWorld when UE position is updated."""
        ue_dict = None
        with self.world._lock:
            if ue_id in self.world.ues:
                ue_dict = self.world.ues[ue_id].to_dict()
        if ue_dict:
            self._broadcast_ws({"type": "ue_moved", "ue": ue_dict})

    def _broadcast_ws(self, msg_dict: Dict[str, Any]) -> None:
        """Broadcast JSON message to all active WebSocket clients."""
        msg_json = json.dumps(msg_dict)
        with self._ws_lock:
            clients = list(self._ws_clients)
        for ws in clients:
            if not ws.closed and self._loop and self._loop.is_running():
                asyncio.run_coroutine_threadsafe(self._safe_ws_send(ws, msg_json), self._loop)

    async def handle_api_world_get(self, request: web.Request) -> web.Response:
        self._check_origin(request)
        state = self.world.get_state()
        return web.json_response(state)

    async def handle_api_cell_add(self, request: web.Request) -> web.Response:
        self._check_origin(request)
        try:
            data = await request.json()
        except Exception:
            return web.json_response({"error": "Invalid JSON"}, status=400)
        try:
            cell = self.world.add_cell(data)
            hook_task = getattr(cell, "_on_added_task", None)
            if hook_task and (inspect.isawaitable(hook_task) or asyncio.iscoroutine(hook_task)):
                await hook_task
            self._broadcast_ws({"type": "cell_added", "cell": cell.to_dict()})
            return web.json_response(cell.to_dict(), status=201)
        except ValueError as e:
            return web.json_response({"error": str(e)}, status=400)

    async def handle_api_cell_update(self, request: web.Request) -> web.Response:
        self._check_origin(request)
        cell_id = request.match_info["id"]
        try:
            data = await request.json()
        except Exception:
            return web.json_response({"error": "Invalid JSON"}, status=400)
        try:
            cell = self.world.update_cell(cell_id, data)
            self._broadcast_ws({"type": "cell_updated", "cell": cell.to_dict()})
            return web.json_response(cell.to_dict(), status=200)
        except KeyError as e:
            return web.json_response({"error": str(e)}, status=404)
        except ValueError as e:
            return web.json_response({"error": str(e)}, status=400)

    async def handle_api_cell_delete(self, request: web.Request) -> web.Response:
        self._check_origin(request)
        cell_id = request.match_info["id"]
        try:
            self.world.delete_cell(cell_id)
            self._broadcast_ws({"type": "cell_deleted", "cell_id": cell_id})
            return web.json_response({"status": "deleted"}, status=200)
        except KeyError as e:
            return web.json_response({"error": str(e)}, status=404)

    async def handle_api_ue_add(self, request: web.Request) -> web.Response:
        self._check_origin(request)
        try:
            data = await request.json()
        except Exception:
            return web.json_response({"error": "Invalid JSON"}, status=400)
        try:
            ue = self.world.add_ue(data)
            hook_task = getattr(ue, "_on_added_task", None)
            if hook_task and (inspect.isawaitable(hook_task) or asyncio.iscoroutine(hook_task)):
                await hook_task
            self._broadcast_ws({"type": "ue_added", "ue": ue.to_dict()})
            return web.json_response(ue.to_dict(), status=201)
        except ValueError as e:
            return web.json_response({"error": str(e)}, status=400)

    async def handle_api_ue_position(self, request: web.Request) -> web.Response:
        self._check_origin(request)
        ue_id = request.match_info["id"]
        try:
            data = await request.json()
        except Exception:
            return web.json_response({"error": "Invalid JSON"}, status=400)
        try:
            pos = data.get("pos")
            if pos is not None and isinstance(pos, (list, tuple)) and len(pos) >= 2:
                x, y = float(pos[0]), float(pos[1])
            else:
                x = float(data.get("x", 0.0))
                y = float(data.get("y", 0.0))
            ue = self.world.update_ue_position(ue_id, x, y)
            return web.json_response(ue.to_dict(), status=200)
        except KeyError as e:
            return web.json_response({"error": str(e)}, status=404)
        except (ValueError, TypeError) as e:
            return web.json_response({"error": str(e)}, status=400)

    async def handle_api_ue_motion(self, request: web.Request) -> web.Response:
        self._check_origin(request)
        ue_id = request.match_info["id"]
        try:
            data = await request.json()
        except Exception:
            return web.json_response({"error": "Invalid JSON"}, status=400)
        try:
            vel = data.get("velocity")
            wps = data.get("waypoints")
            ue = self.world.update_ue_motion(ue_id, velocity=vel, waypoints=wps)
            self._broadcast_ws({"type": "ue_motion_updated", "ue": ue.to_dict()})
            return web.json_response(ue.to_dict(), status=200)
        except KeyError as e:
            return web.json_response({"error": str(e)}, status=404)
        except ValueError as e:
            return web.json_response({"error": str(e)}, status=400)

    async def handle_api_ue_mode(self, request: web.Request) -> web.Response:
        self._check_origin(request)
        ue_id = request.match_info["id"]
        try:
            data = await request.json()
        except Exception:
            return web.json_response({"error": "Invalid JSON"}, status=400)
        try:
            mode = data.get("mode")
            add_scg = data.get("add_scg")
            ue = self.world.update_ue_mode(ue_id, mode=mode, add_scg=add_scg)
            self._broadcast_ws({"type": "ue_moved", "ue": ue.to_dict()})
            return web.json_response(ue.to_dict(), status=200)
        except KeyError as e:
            return web.json_response({"error": str(e)}, status=404)
        except ValueError as e:
            return web.json_response({"error": str(e)}, status=400)

    async def handle_api_ue_delete(self, request: web.Request) -> web.Response:
        self._check_origin(request)
        ue_id = request.match_info["id"]
        try:
            self.world.delete_ue(ue_id)
            self._broadcast_ws({"type": "ue_deleted", "ue_id": ue_id})
            return web.json_response({"status": "deleted"}, status=200)
        except KeyError as e:
            return web.json_response({"error": str(e)}, status=404)

    async def handle_api_clock_run(self, request: web.Request) -> web.Response:
        self._check_origin(request)
        self.step_controller.run()
        self._broadcast_ws({"type": "clock_status", "status": "running"})
        return web.json_response({"status": "running"}, status=200)

    async def handle_api_clock_pause(self, request: web.Request) -> web.Response:
        self._check_origin(request)
        self.step_controller.pause()
        self._broadcast_ws({"type": "clock_status", "status": "paused"})
        return web.json_response({"status": "paused"}, status=200)

    async def handle_api_clock_step(self, request: web.Request) -> web.Response:
        self._check_origin(request)
        delta_ms = None
        if request.can_read_body:
            try:
                body = await request.json()
                delta_ms = body.get("delta_ms")
            except Exception:
                pass
        self.step_controller.step(delta_ms=delta_ms)
        self._broadcast_ws({"type": "clock_status", "status": "stepped"})
        return web.json_response({"status": "stepped"}, status=200)

    async def handle_api_rsrp_map(self, request: web.Request) -> web.Response:
        self._check_origin(request)
        try:
            min_x = float(request.query.get("min_x", -500.0))
            max_x = float(request.query.get("max_x", 500.0))
            min_y = float(request.query.get("min_y", -500.0))
            max_y = float(request.query.get("max_y", 500.0))
            step_m = float(request.query.get("step_m", 50.0))
            grid = self.world.compute_rsrp_grid(min_x, max_x, min_y, max_y, step_m)
            return web.json_response(grid, status=200)
        except ValueError as e:
            return web.json_response({"error": str(e)}, status=400)

    async def handle_api_mdt_logs(self, request: web.Request) -> web.Response:
        """GET /api/world/mdt_logs - Return all recorded MDT measurement points."""
        self._check_origin(request)
        try:
            ue_id = request.query.get("ue_id")
            logs = self.world.get_mdt_logs(ue_id) if hasattr(self.world, "get_mdt_logs") else []
            return web.json_response({
                "status": "ok",
                "count": len(logs),
                "mdt_logs": logs,
            }, status=200)
        except Exception as e:
            return web.json_response({"error": str(e)}, status=400)

    async def handle_api_procedures(self, request: web.Request) -> web.Response:
        self._check_origin(request)
        with self._events_lock:
            events_copy = list(self.events)
        procs = self.classifier.classify_events(events_copy)
        ue_id_filter = request.query.get("ue_id")
        if ue_id_filter:
            procs = [p for p in procs if p.ue_id == ue_id_filter or not p.ue_id]
        return web.json_response([p.to_dict() for p in procs])

    async def handle_api_procedure_detail(self, request: web.Request) -> web.Response:
        self._check_origin(request)
        proc_id = request.match_info["id"]
        with self._events_lock:
            events_copy = list(self.events)
        procs = self.classifier.classify_events(events_copy)
        target = next((p for p in procs if p.id == proc_id), None)
        if target is None:
            return web.json_response({"error": f"Procedure '{proc_id}' not found"}, status=404)
        return web.json_response(target.to_dict())

    async def handle_api_procedure_svg(self, request: web.Request) -> web.Response:
        self._check_origin(request)
        proc_id = request.match_info["id"]
        with self._events_lock:
            events_copy = list(self.events)
        procs = self.classifier.classify_events(events_copy)
        target = next((p for p in procs if p.id == proc_id), None)
        if target is None:
            return web.Response(text="Procedure not found", status=404)
        svg_str = generate_svg_diagram(target.events, width=1000)
        return web.Response(
            text=svg_str,
            content_type="image/svg+xml",
            headers={"Content-Disposition": f'attachment; filename="{proc_id}_sequence.svg"'},
        )

    async def handle_api_procedure_png(self, request: web.Request) -> web.Response:
        self._check_origin(request)
        proc_id = request.match_info["id"]
        with self._events_lock:
            events_copy = list(self.events)
        procs = self.classifier.classify_events(events_copy)
        target = next((p for p in procs if p.id == proc_id), None)
        if target is None:
            return web.Response(text="Procedure not found", status=404)
        png_bytes = generate_png_diagram(target.events, width=1200, height=800)
        return web.Response(
            body=png_bytes,
            content_type="image/png",
            headers={"Content-Disposition": f'attachment; filename="{proc_id}_sequence.png"'},
        )

    async def handle_api_event_inspect(self, request: web.Request) -> web.Response:
        self._check_origin(request)
        seq_str = request.match_info["seq"]
        with self._events_lock:
            events_copy = list(self.events)

        target_ev = None
        try:
            seq_num = int(seq_str)
            target_ev = next((e for e in events_copy if e.get("seq") == seq_num), None)
        except ValueError:
            pass

        if target_ev is None:
            try:
                idx = int(seq_str)
                if 0 <= idx < len(events_copy):
                    target_ev = events_copy[idx]
            except ValueError:
                pass

        if target_ev is None:
            return web.json_response({"error": f"Event '{seq_str}' not found"}, status=404)

        raw_hex_str = target_ev.get("raw_hex", "")
        formatted_hex = format_hex_dump(raw_hex_str)
        enriched = enrich_decode_tree(
            tree=target_ev.get("decode_tree"),
            msg_name=target_ev.get("name", ""),
            interface=target_ev.get("interface", ""),
            protocol=target_ev.get("protocol", ""),
            existing_explanation=target_ev.get("explanation", target_ev.get("giai_thich", "")),
        )

        return web.json_response({
            "event": target_ev,
            "hex_dump": formatted_hex,
            "decode_tree": enriched["tree"],
            "explanation_vi": enriched["explanation_vi"],
        })

    def start(self) -> None:
        """Start web server in background thread."""
        ready_ev = threading.Event()

        def run_thread():
            self._loop = asyncio.new_event_loop()
            asyncio.set_event_loop(self._loop)

            async def _start():
                self._runner = web.AppRunner(self.app)
                await self._runner.setup()
                self._site = web.TCPSite(self._runner, self.host, self.port)
                await self._site.start()
                ready_ev.set()

            self._loop.run_until_complete(_start())
            try:
                self._loop.run_forever()
            finally:
                try:
                    tasks = [t for t in asyncio.all_tasks(self._loop) if not t.done()]
                    for t in tasks:
                        t.cancel()
                    if tasks:
                        self._loop.run_until_complete(asyncio.gather(*tasks, return_exceptions=True))
                    self._loop.run_until_complete(self._loop.shutdown_asyncgens())
                except Exception:
                    pass
                self._loop.close()

        self._thread = threading.Thread(target=run_thread, daemon=True, name="EmuWebAppThread")
        self._thread.start()
        if not ready_ev.wait(timeout=5.0):
            raise TimeoutError("Failed to start EmuWebApp within timeout")

        if self.collector and hasattr(self.collector, "add_listener"):
            self.collector.add_listener(self.add_event)
            if hasattr(self.collector, "get_events"):
                for ev in self.collector.get_events():
                    self.add_event(ev)

    def _node_trace_callback(self, event: Dict[str, Any]) -> None:
        """Record live node trace event in dashboard and forward to optional trace_callback."""
        if self._trace_callback:
            try:
                self._trace_callback(event)
            except Exception as exc:
                logger.warning(f"EmuWebApp live node trace_callback error: {exc}")
        self.add_event(event)

    async def _default_on_cell_added(self, cell: Any) -> None:
        """Start real gNB runtime stack (N2, Air, RRC, Xn, Broadcaster) and link Xn peers."""
        from emu5g.gnb.broadcast import GnbBroadcaster
        from emu5g.gnb.n2 import GnbN2Client
        from emu5g.gnb.rrc_conn import GnbRrcConnController
        from emu5g.gnb.xn import GnbXnServer
        from emu5g.radio.air import AirClient

        pci = int(cell.pci)
        local_ip = f"127.0.0.{pci + 1}" if 1 <= pci <= 250 else "127.0.0.2"

        n2 = GnbN2Client(
            gnb_id=pci,
            local_ip=local_ip,
            amf_ip=self._amf_ip,
            amf_port=self._amf_port,
            clock=self._clock,
            trace_callback=self._node_trace_callback,
        )
        setup_ok = await n2.setup()
        if not setup_ok:
            raise RuntimeError(
                f"gNB {cell.id} (PCI={pci}) NGAP setup to AMF {self._amf_ip}:{self._amf_port} failed"
            )

        air = AirClient(
            entity_id=cell.id,
            entity_type="gnb",
            air_host=self._air_host,
            air_port=self._air_port,
            pci=pci,
            local_clock=self._clock,
        )
        air.connect()

        rrc = GnbRrcConnController(
            cell_id=cell.id,
            clock=self._clock,
            pci=pci,
            ip=local_ip,
            trace_callback=self._node_trace_callback,
            n2_client=n2,
            air_client=air,
            require_ciphering=True,
            auto_capability_enquiry=True,
            auto_meas_config=True,
        )

        xn_port = self._xn_ports.get(pci)
        if xn_port is None:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.bind((local_ip, 0))
                xn_port = s.getsockname()[1]

        xn = GnbXnServer(
            gnb_pci=pci,
            host=local_ip,
            port=xn_port,
            rrc_conn=rrc,
            clock=self._clock,
            trace_callback=self._node_trace_callback,
        )
        await xn.start()
        rrc.xn_server = xn

        bc = GnbBroadcaster(
            cell_id=cell.id,
            clock=self._clock,
            pci=pci,
            tac=1,
            broadcast_callback=lambda ev, a=air: a.send(ev),
            trace_callback=self._node_trace_callback,
        )
        bc.start()

        self.world.link_cell_node(cell.id, rrc, air_client=air)

        with self._live_nodes_lock:
            existing_peers = list(self._live_gnbs.items())
            self._live_gnbs[pci] = {
                "cell_id": cell.id,
                "local_ip": local_ip,
                "xn_port": xn_port,
                "n2": n2,
                "air": air,
                "rrc": rrc,
                "xn": xn,
                "bc": bc,
            }

        for other_pci, other_info in existing_peers:
            if other_pci == pci:
                continue
            xn.register_peer(peer_pci=other_pci, host=other_info["local_ip"], port=other_info["xn_port"])
            other_info["xn"].register_peer(peer_pci=pci, host=local_ip, port=xn_port)

    async def _default_on_ue_added(self, ue: Any) -> None:
        """Start real UE runtime stack (AirClient, Usim, UeRrcConnController) and initiate registration."""
        from emu5g.radio.air import AirClient
        from emu5g.ue.rrc_conn import UeRrcConnController
        from emu5g.ue.usim import Usim

        target_pci = ue.serving_cell
        if target_pci is None:
            with self._live_nodes_lock:
                target_pci = next(iter(self._live_gnbs.keys()), 1)

        ue_air = AirClient(
            entity_id=ue.id,
            entity_type="ue",
            air_host=self._air_host,
            air_port=self._air_port,
            pci=target_pci,
            local_clock=self._clock,
        )
        ue_air.connect()
        ue_air.update_position(ue.pos[0], ue.pos[1])

        usim = Usim(supi=ue.supi, subscribers_path=self._subscribers_path)
        ue_rrc = UeRrcConnController(
            ue_id=ue.id,
            clock=self._clock,
            pci=target_pci,
            usim=usim,
            air_client=ue_air,
            trace_callback=self._node_trace_callback,
            require_ciphering=True,
        )

        self.world.link_ue_node(ue.id, ue_rrc, air_client=ue_air)

        with self._live_nodes_lock:
            preamble = self._next_preamble
            self._next_preamble = 16 + ((self._next_preamble - 16 + 1) % 48)
            self._live_ues[ue.id] = {
                "air": ue_air,
                "rrc": ue_rrc,
                "usim": usim,
            }

        if self._auto_connect_ue:
            ue_rrc.start_connection(preamble_index=preamble)

    async def _stop_live_nodes(self) -> None:
        """Stop and clean up all live gNB and UE nodes created by EmuWebApp."""
        with self._live_nodes_lock:
            gnbs = list(self._live_gnbs.values())
            ues = list(self._live_ues.values())
            self._live_gnbs.clear()
            self._live_ues.clear()

        for ginfo in gnbs:
            try:
                ginfo["bc"].stop()
            except Exception:
                pass
            try:
                ginfo["rrc"].stop()
            except Exception:
                pass
            try:
                ginfo["air"].close()
            except Exception:
                pass
            try:
                await ginfo["xn"].stop()
            except Exception:
                pass
            try:
                await ginfo["n2"].disconnect()
            except Exception:
                pass

        for uinfo in ues:
            try:
                uinfo["rrc"].stop()
            except Exception:
                pass
            try:
                uinfo["air"].close()
            except Exception:
                pass

    def stop(self) -> None:
        """Stop web server gracefully."""
        if self.collector and hasattr(self.collector, "remove_listener"):
            try:
                self.collector.remove_listener(self.add_event)
            except Exception:
                pass

        if self._loop and self._loop.is_running():
            async def _stop():
                await self._stop_live_nodes()
                with self._ws_lock:
                    ws_list = list(self._ws_clients)
                for ws in ws_list:
                    try:
                        await ws.close()
                    except Exception:
                        pass
                with self._ws_lock:
                    self._ws_clients.clear()
                if self._site:
                    await self._site.stop()
                if self._runner:
                    await self._runner.cleanup()

            future = asyncio.run_coroutine_threadsafe(_stop(), self._loop)
            try:
                future.result(timeout=5.0)
            except Exception:
                pass
            self._loop.call_soon_threadsafe(self._loop.stop)

        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
