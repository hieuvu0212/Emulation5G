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
import ipaddress
import json
import logging
import os
from pathlib import Path
import struct
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Set, Tuple
import zlib

import aiohttp
from aiohttp import web

from emu5g.dictionary.lookup import lookup, lookup_event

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

    def step(self) -> None:
        """Advance one signaling message step (PLAN §6.2).

        Issues a GRANT to the gate_send / SimClockServer barrier for pending SEND_REQ,
        or releases pending mock events until exactly one message with kind='msg' is released.
        """
        # 1. Coordinate with real SimClockServer if present (acts as gate_send GRANT)
        if self.simclock_server:
            try:
                self.simclock_server.grant()
            except Exception as e:
                logger.debug(f"SimClock grant called: {e}")

        # 2. Release from pending mock event queue (for standalone test fixtures)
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
    ):
        # Security: Bind exclusively to loopback addresses
        if not is_loopback(host):
            raise ValueError(
                f"Binding to non-loopback address '{host}' is prohibited for security. "
                "Only loopback addresses (127.0.0.0/8) are permitted."
            )

        self.host = host
        self.port = port
        self.simclock_server = simclock_server
        self.collector = collector

        self.events: List[Dict[str, Any]] = []
        self._events_lock = threading.Lock()
        self._ws_clients: Set[web.WebSocketResponse] = set()
        self._ws_lock = threading.Lock()

        self.step_controller = StepController(
            simclock_server=simclock_server,
            collector=collector,
            mock_events=mock_events,
            on_event_released=self.add_event,
        )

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
            seq = enriched.get("seq")
            if seq is not None and any(e.get("seq") == seq for e in self.events):
                return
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
        if origin and origin not in allowed_origins:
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
                    if action == "step":
                        # Execute step in background or thread pool without blocking WS loop
                        loop = asyncio.get_running_loop()
                        await loop.run_in_executor(None, self.step_controller.step)
                    elif action == "pause":
                        loop = asyncio.get_running_loop()
                        await loop.run_in_executor(None, self.step_controller.pause)
                    else:
                        logger.warning(f"Unknown WS action: {action!r}")
                elif msg.type == aiohttp.WSMsgType.ERROR:
                    logger.debug(f"WS error: {ws.exception()}")
        finally:
            with self._ws_lock:
                self._ws_clients.discard(ws)

        return ws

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
            self._loop.run_forever()

        self._thread = threading.Thread(target=run_thread, daemon=True, name="EmuWebAppThread")
        self._thread.start()
        if not ready_ev.wait(timeout=5.0):
            raise TimeoutError("Failed to start EmuWebApp within timeout")

        if self.collector and hasattr(self.collector, "add_listener"):
            self.collector.add_listener(self.add_event)
            if hasattr(self.collector, "get_events"):
                for ev in self.collector.get_events():
                    self.add_event(ev)

    def stop(self) -> None:
        """Stop web server gracefully."""
        if self.collector and hasattr(self.collector, "remove_listener"):
            try:
                self.collector.remove_listener(self.add_event)
            except Exception:
                pass

        if self._loop and self._loop.is_running():
            async def _stop():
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
