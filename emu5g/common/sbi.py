"""Service Based Interface (SBI) HTTP/1.1 JSON foundation (Task T2.2a per TS 29.500, TS 29.571).

Provides:
- ProblemDetails error structure (TS 29.571 §5.2.4.1).
- HTTP/1.1 message formatters for PCAPNG trace emission (Wireshark HTTP/JSON dissection).
- Trace helper emitting TraceEvent proto=http, iface=SBI with tcp source and destination ports.
- aiohttp HTTP/1.1 server runner and JSON client session.
"""

import json
import logging
from typing import Any, Callable, Dict, Optional, Tuple
from aiohttp import web, ClientSession

from emu5g.common.trace import make_trace_event

logger = logging.getLogger(__name__)


def make_problem_details(
    status: int,
    cause: str,
    detail: Optional[str] = None,
    instance: Optional[str] = None,
) -> Dict[str, Any]:
    """Create standard 3GPP ProblemDetails dictionary (TS 29.571 §5.2.4.1)."""
    prob = {
        "status": status,
        "cause": cause,
    }
    if detail:
        prob["detail"] = detail
    if instance:
        prob["instance"] = instance
    return prob


def format_http_request_bytes(
    method: str,
    path: str,
    host: str,
    body: bytes = b"",
    content_type: str = "application/json",
    extra_headers: Optional[Dict[str, str]] = None,
) -> bytes:
    """Format standard HTTP/1.1 Request wire bytes for PCAPNG."""
    lines = [
        f"{method.upper()} {path} HTTP/1.1",
        f"Host: {host}",
        f"Content-Type: {content_type}",
        f"Content-Length: {len(body)}",
        "Connection: keep-alive",
        "User-Agent: Emu5G-SBI/1.0",
    ]
    if extra_headers:
        for k, v in extra_headers.items():
            lines.append(f"{k}: {v}")
    lines.append("")
    lines.append("")
    header_bytes = "\r\n".join(lines).encode("utf-8")
    return header_bytes + body


def format_http_response_bytes(
    status_code: int,
    status_text: str,
    body: bytes = b"",
    content_type: str = "application/json",
    extra_headers: Optional[Dict[str, str]] = None,
) -> bytes:
    """Format standard HTTP/1.1 Response wire bytes for PCAPNG."""
    lines = [
        f"HTTP/1.1 {status_code} {status_text}",
        f"Content-Type: {content_type}",
        f"Content-Length: {len(body)}",
        "Connection: keep-alive",
        "Server: Emu5G-SBI/1.0",
    ]
    if extra_headers:
        for k, v in extra_headers.items():
            lines.append(f"{k}: {v}")
    lines.append("")
    lines.append("")
    header_bytes = "\r\n".join(lines).encode("utf-8")
    return header_bytes + body


class SbiServer:
    """Base class for HTTP/1.1 SBI microservice servers."""

    def __init__(
        self,
        name: str,
        host: str,
        port: int = 80,
        trace_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
    ):
        self.name = name
        self.host = host
        self.port = port
        self.trace_callback = trace_callback
        self.app = web.Application()
        self.runner: Optional[web.AppRunner] = None
        self.site: Optional[web.TCPSite] = None

    def trace_http_response(
        self,
        client_ip: str,
        client_port: int,
        status_code: int,
        status_text: str,
        body_dict: Any,
        headers: Optional[Dict[str, str]] = None,
    ) -> None:
        """Emit TraceEvent for HTTP response (server is the sender)."""
        if not self.trace_callback:
            return
        body_bytes = json.dumps(body_dict).encode("utf-8") if body_dict is not None else b""
        wire_bytes = format_http_response_bytes(
            status_code=status_code,
            status_text=status_text,
            body=body_bytes,
            extra_headers=headers,
        )
        ev = make_trace_event(
            run_id=f"sbi_{self.name.lower()}",
            ts_sim_ms=0,
            src=self.name,
            dst="Client",
            iface="SBI",
            proto="http",
            name=f"HTTP/1.1 {status_code} {status_text}",
            kind="msg",
            raw_hex=wire_bytes.hex(),
            plain_hex=wire_bytes.hex(),
            l4={
                "proto": "tcp",
                "src": f"{self.host}:{self.port}",
                "dst": f"{client_ip}:{client_port}",
            },
        )
        self.trace_callback(ev)

    async def start(self) -> None:
        """Start listening on the configured host and port."""
        self.runner = web.AppRunner(self.app)
        await self.runner.setup()
        self.site = web.TCPSite(self.runner, self.host, self.port)
        await self.site.start()
        logger.info(f"{self.name} SBI listening on http://{self.host}:{self.port}")

    async def stop(self) -> None:
        """Stop server."""
        if self.runner:
            await self.runner.cleanup()
        logger.info(f"{self.name} SBI stopped")
