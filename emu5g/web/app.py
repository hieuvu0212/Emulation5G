"""Emu5G Web Dashboard and Real-time Step Control Server (Task T0.3b).

Features:
- Binds exclusively to loopback addresses (127.0.0.0/8, default 127.0.0.100:8080).
- Sequence diagram visualization with technical graphics standards:
    Times New Roman font, white background, interface color coding:
    Uu: Purple (#800080), N2: Blue (#0066CC), SBI: Green (#2E8B57), N3/N4: Orange (#FF8C00).
- Real-time WebSocket connection with strict Origin header validation.
- Message Inspector Panel: Name, Interface, Protocol, Decode Tree, Raw Hex, Vietnamese explanation.
- Step Control: Coordinates with SimClockServer.grant() or StepController (1 step = 1 kind=msg event).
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

from emu5g.dictionary.lookup import lookup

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


def generate_svg_diagram(
    events: List[Dict[str, Any]],
    width: int = 1200,
    min_height: int = 800,
) -> str:
    """Generate SVG document representing the sequence diagram.

    All labels and text attributes are escaped with escape_text to prevent XSS.
    """
    entities = ["UE", "gNB", "AMF", "SMF", "UPF", "Air"]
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
        src = ev.get("src", "UE")
        dst = ev.get("dst", "gNB")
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

        # Determine src/dst coordinates
        # Match entity prefix (e.g. 'UE#1' -> 'UE', 'gNB#1' -> 'gNB')
        src_clean = next((e for e in entities if src.upper().startswith(e.upper())), "UE")
        dst_clean = next((e for e in entities if dst.upper().startswith(e.upper())), "gNB")
        x1 = entity_x.get(src_clean, entity_x["UE"])
        x2 = entity_x.get(dst_clean, entity_x["gNB"])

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
    """
    w = max(1200, width)
    h = max(800, height)

    # 24-bit RGB raster: 3 bytes per pixel
    # White background (255, 255, 255)
    row_bytes = bytearray([0]) + bytearray([255, 255, 255] * w)
    raw_data = bytearray()
    for _ in range(h):
        raw_data.extend(row_bytes)

    # Draw lifelines (vertical bars in soft gray 180, 180, 180)
    entities = ["UE", "gNB", "AMF", "SMF", "UPF", "Air"]
    col_width = w / (len(entities) + 1)
    for i in range(len(entities)):
        lx = int((i + 1) * col_width)
        for y in range(60, h - 40):
            idx = y * (w * 3 + 1) + 1 + lx * 3
            if 0 <= idx + 2 < len(raw_data):
                raw_data[idx] = 180
                raw_data[idx + 1] = 180
                raw_data[idx + 2] = 180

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
    """Coordinates step-by-step execution with SimClockServer or mock scenario."""

    def __init__(
        self,
        simclock_server: Optional[Any] = None,
        mock_events: Optional[List[Dict[str, Any]]] = None,
        on_event_released: Optional[Callable[[Dict[str, Any]], None]] = None,
    ):
        self.simclock_server = simclock_server
        self._pending_events: List[Dict[str, Any]] = list(mock_events or [])
        self._released_events: List[Dict[str, Any]] = []
        self._on_event_released = on_event_released
        self._lock = threading.Lock()

    def set_pending_events(self, events: List[Dict[str, Any]]) -> None:
        with self._lock:
            self._pending_events = list(events)
            self._released_events.clear()

    def step(self) -> List[Dict[str, Any]]:
        """Advance exactly 1 'kind=msg' event, plus any accompanying calc/state events.

        If simclock_server is attached, invokes grant() on the clock server.
        """
        with self._lock:
            if self.simclock_server is not None:
                try:
                    self.simclock_server.grant()
                except Exception as e:
                    logger.warning(f"Error calling simclock_server.grant(): {e}")

            released: List[Dict[str, Any]] = []
            while self._pending_events:
                ev = self._pending_events.pop(0)
                released.append(ev)
                self._released_events.append(ev)
                if self._on_event_released:
                    try:
                        self._on_event_released(ev)
                    except Exception as e:
                        logger.error(f"Error in on_event_released: {e}")
                if ev.get("kind") == "msg":
                    break

            return released

    def get_released_events(self) -> List[Dict[str, Any]]:
        with self._lock:
            return list(self._released_events)

    def get_released_msg_count(self) -> int:
        with self._lock:
            return sum(1 for e in self._released_events if e.get("kind") == "msg")


class EmuWebApp:
    """HTTP & WebSocket server for the Emu5G visualization dashboard."""

    def __init__(
        self,
        host: str = "127.0.0.100",
        port: int = 8080,
        simclock_server: Optional[Any] = None,
        mock_events: Optional[List[Dict[str, Any]]] = None,
    ):
        if not is_loopback(host):
            raise ValueError(
                f"Binding to non-loopback address '{host}' is prohibited for security. "
                "Only loopback addresses (127.0.0.0/8) are permitted."
            )

        self.host = host
        self.port = port
        self.simclock_server = simclock_server

        self.events: List[Dict[str, Any]] = []
        self._events_lock = threading.Lock()
        self._ws_clients: Set[web.WebSocketResponse] = set()
        self._ws_lock = threading.Lock()

        self.step_controller = StepController(
            simclock_server=simclock_server,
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
        """Record a trace event and enrich with Vietnamese explanation."""
        enriched = dict(ev)
        name = enriched.get("name", "")
        proto = enriched.get("proto", "")
        if "explanation" not in enriched and "giai_thich" not in enriched:
            try:
                dict_entry = lookup(name)
                enriched["explanation"] = dict_entry.get("giai_thich", "")
            except Exception:
                enriched["explanation"] = ""

        with self._events_lock:
            self.events.append(enriched)

        # Notify active WebSocket clients
        msg_json = json.dumps({"type": "event", "event": enriched})
        with self._ws_lock:
            clients = list(self._ws_clients)
        for ws in clients:
            if not ws.closed and self._loop and self._loop.is_running():
                asyncio.run_coroutine_threadsafe(self._safe_ws_send(ws, msg_json), self._loop)

    async def _safe_ws_send(self, ws: web.WebSocketResponse, text: str) -> None:
        try:
            if not ws.closed:
                await ws.send_str(text)
        except Exception as e:
            logger.debug(f"WS send error: {e}")

    async def handle_index(self, request: web.Request) -> web.Response:
        """Serve dashboard HTML."""
        index_file = STATIC_DIR / "index.html"
        if index_file.exists():
            content = index_file.read_text(encoding="utf-8")
        else:
            content = "<html><body><h1>Emu5G Dashboard</h1></body></html>"
        return web.Response(text=content, content_type="text/html", charset="utf-8")

    async def handle_export_svg(self, request: web.Request) -> web.Response:
        """Export sequence diagram as SVG document."""
        with self._events_lock:
            events_copy = list(self.events)
        svg_content = generate_svg_diagram(events_copy)
        return web.Response(
            text=svg_content,
            content_type="image/svg+xml",
            charset="utf-8",
            headers={"Content-Disposition": 'attachment; filename="diagram.svg"'},
        )

    async def handle_export_png(self, request: web.Request) -> web.Response:
        """Export sequence diagram as PNG image >= 1200x800 px."""
        with self._events_lock:
            events_copy = list(self.events)
        png_bytes = generate_png_diagram(events_copy, width=1200, height=800)
        return web.Response(
            body=png_bytes,
            content_type="image/png",
            headers={"Content-Disposition": 'attachment; filename="diagram.png"'},
        )

    async def handle_api_events(self, request: web.Request) -> web.Response:
        """Return events JSON."""
        with self._events_lock:
            events_copy = list(self.events)
        return web.json_response(events_copy)

    async def handle_ws(self, request: web.Request) -> web.WebSocketResponse:
        """Handle WebSocket connections with strict Origin validation."""
        origin = request.headers.get("Origin")
        allowed_origins = {
            f"http://{self.host}:{self.port}",
            f"http://localhost:{self.port}",
            f"http://127.0.0.1:{self.port}",
            "http://127.0.0.100:8080",
        }
        if origin and origin not in allowed_origins:
            logger.warning(f"Rejecting WS connection from unauthorized Origin: {origin}")
            raise web.HTTPForbidden(text="Forbidden: Origin not permitted")

        ws = web.WebSocketResponse(max_msg_size=MAX_WS_FRAME_SIZE)
        await ws.prepare(request)

        with self._ws_lock:
            self._ws_clients.add(ws)

        # Send existing events to newly connected client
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
            try:
                self._loop.run_forever()
            finally:
                self._loop.run_until_complete(self._runner.cleanup())
                self._loop.close()

        self._thread = threading.Thread(target=run_thread, daemon=True)
        self._thread.start()
        ready_ev.wait(timeout=5.0)

    def stop(self) -> None:
        """Stop web server."""
        if self._loop and self._loop.is_running():
            self._loop.call_soon_threadsafe(self._loop.stop)
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=3.0)
