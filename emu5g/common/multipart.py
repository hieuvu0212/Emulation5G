"""Multipart/Related Parser and Serializer for 3GPP 5G SBI (TS 29.500 §6.1).

Handles multipart/related HTTP bodies containing JSON metadata and binary
N1/N2 message containers (application/vnd.3gpp.5gnas, application/vnd.3gpp.ngap)
identified by Content-ID.
"""

from email import policy
from email.parser import BytesParser
import io
import re
from typing import Any, Dict, List, Optional, Tuple


def build_multipart_related(
    parts: Any,
    boundary: str = "----Boundary_5GS_SBI",
) -> Tuple[bytes, str]:
    """Build a multipart/related payload from a list of parts.

    Supports either:
    - List of tuples: (content_id, content_type, payload_bytes)
    - List of dicts: {"content_type": str, "body" or "data": bytes, "headers": {"Content-ID": ...}}
    """
    buf = bytearray()
    for item in parts:
        if isinstance(item, dict):
            cid = item.get("content_id") or item.get("headers", {}).get("Content-ID", "")
            ctype = item.get("content_type", "application/octet-stream")
            payload = item.get("body", item.get("data", b""))
        else:
            cid, ctype, payload = item

        buf.extend(f"--{boundary}\r\n".encode("ascii"))
        if cid:
            clean_cid = cid.strip("<>")
            buf.extend(f"Content-ID: <{clean_cid}>\r\n".encode("ascii"))
        buf.extend(f"Content-Type: {ctype}\r\n\r\n".encode("ascii"))
        buf.extend(payload)
        buf.extend(b"\r\n")

    buf.extend(f"--{boundary}--\r\n".encode("ascii"))
    content_type_hdr = f'multipart/related; boundary="{boundary}"'
    return bytes(buf), content_type_hdr


def parse_multipart_related(
    arg1: Any,
    arg2: Any,
) -> List[Dict[str, Any]]:
    """Parse a multipart/related payload into parts.

    Accepts arguments in either order: (body, content_type) or (content_type, body).

    Returns:
        List of dicts: [{"content_id": str, "content_type": str, "body": bytes, "data": bytes}]
    """
    if isinstance(arg1, str) and isinstance(arg2, (bytes, bytearray)):
        content_type_hdr = arg1
        body = bytes(arg2)
    elif isinstance(arg1, (bytes, bytearray)) and isinstance(arg2, str):
        body = bytes(arg1)
        content_type_hdr = arg2
    else:
        raise ValueError("parse_multipart_related requires one string (Content-Type) and one bytes (body)")

    match = re.search(r'boundary=(?:"([^"]+)"|([^\s;]+))', content_type_hdr)
    if not match:
        raise ValueError(f"No boundary found in Content-Type: {content_type_hdr}")

    boundary = (match.group(1) or match.group(2)).encode("ascii")

    parts = []
    # Split by boundary
    delimiter = b"--" + boundary
    raw_parts = body.split(delimiter)
    for raw_part in raw_parts:
        raw_part = raw_part.strip(b"\r\n-")
        if not raw_part:
            continue

        # Separate headers and payload
        header_sep = b"\r\n\r\n"
        if header_sep not in raw_part:
            continue
        hdr_section, payload = raw_part.split(header_sep, 1)

        # Parse part headers
        cid = ""
        ctype = "application/octet-stream"
        for line in hdr_section.split(b"\r\n"):
            line_str = line.decode("ascii", errors="replace")
            if ":" in line_str:
                hname, hval = line_str.split(":", 1)
                hname = hname.strip().lower()
                hval = hval.strip()
                if hname == "content-id":
                    cid = hval.strip("<>")
                elif hname == "content-type":
                    ctype = hval

        parts.append({
            "content_id": cid,
            "content_type": ctype,
            "body": payload,
            "data": payload,
        })

    return parts
    # Split by boundary
    delimiter = b"--" + boundary
    raw_parts = body.split(delimiter)

    for p in raw_parts:
        p_strip = p.strip()
        if not p_strip or p_strip == b"--":
            continue

        # Split headers and body at \r\n\r\n or \n\n
        if b"\r\n\r\n" in p:
            raw_headers, raw_body = p.split(b"\r\n\r\n", 1)
        elif b"\n\n" in p:
            raw_headers, raw_body = p.split(b"\n\n", 1)
        else:
            continue

        # Strip trailing CRLF from body
        if raw_body.endswith(b"\r\n"):
            raw_body = raw_body[:-2]
        elif raw_body.endswith(b"\n"):
            raw_body = raw_body[:-1]

        cid = ""
        ctype = ""
        for line in raw_headers.decode("ascii", errors="replace").splitlines():
            line = line.strip()
            if line.lower().startswith("content-id:"):
                cid = line.split(":", 1)[1].strip().strip("<>")
            elif line.lower().startswith("content-type:"):
                ctype = line.split(":", 1)[1].strip()

        parts.append({
            "content_id": cid,
            "content_type": ctype,
            "data": raw_body,
        })

    return parts
