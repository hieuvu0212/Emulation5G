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
    parts: List[Tuple[str, str, bytes]],
    boundary: str = "----Boundary_5GS_SBI",
) -> Tuple[bytes, str]:
    """Build a multipart/related payload from a list of parts.

    Args:
        parts: List of tuples (content_id, content_type, payload_bytes).
        boundary: Boundary delimiter string.

    Returns:
        (body_bytes, content_type_header_value)
    """
    buf = bytearray()
    for cid, ctype, payload in parts:
        buf.extend(f"--{boundary}\r\n".encode("ascii"))
        if cid:
            # Clean content ID (without brackets)
            clean_cid = cid.strip("<>")
            buf.extend(f"Content-ID: <{clean_cid}>\r\n".encode("ascii"))
        buf.extend(f"Content-Type: {ctype}\r\n\r\n".encode("ascii"))
        buf.extend(payload)
        buf.extend(b"\r\n")

    buf.extend(f"--{boundary}--\r\n".encode("ascii"))
    content_type_hdr = f'multipart/related; boundary="{boundary}"'
    return bytes(buf), content_type_hdr


def parse_multipart_related(
    body: bytes,
    content_type_hdr: str,
) -> List[Dict[str, Any]]:
    """Parse a multipart/related payload into parts.

    Returns:
        List of dicts: [{"content_id": str, "content_type": str, "data": bytes}]
    """
    # Extract boundary from header
    match = re.search(r'boundary=(?:"([^"]+)"|([^\s;]+))', content_type_hdr)
    if not match:
        raise ValueError(f"No boundary found in Content-Type: {content_type_hdr}")

    boundary = (match.group(1) or match.group(2)).encode("ascii")

    parts = []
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
