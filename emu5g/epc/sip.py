"""SIP (Session Initiation Protocol) Message Codecs per RFC 3261 and 3GPP TS 24.229.

Provides robust encoding and decoding for VoLTE IMS and VoNR signaling:
- REGISTER / 401 Unauthorized (IMS-AKA) / 200 OK
- INVITE (SDP offer) / 183 Session Progress (SDP answer) / PRACK / 200 OK (PRACK)
- UPDATE / 200 OK (UPDATE) / 180 Ringing / 200 OK (INVITE) / ACK
- BYE / 200 OK (BYE)
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple, Union


def build_sip_register(
    user_uri: str,
    domain: str = "ims.mnc001.mcc001.3gppnetwork.org",
    call_id: str = "reg-001@10.45.0.2",
    cseq: int = 1,
    contact_ip: str = "10.45.0.2",
    contact_port: int = 5060,
    from_tag: str = "tag01",
    auth_header: Optional[str] = None,
    expires: int = 3600,
) -> bytes:
    """Build SIP REGISTER request."""
    to_uri = f"<sip:{user_uri}@{domain}>"
    from_uri = f"<sip:{user_uri}@{domain}>;tag={from_tag}"
    contact = f"<sip:{user_uri}@{contact_ip}:{contact_port}>"
    via = f"SIP/2.0/UDP {contact_ip}:{contact_port};branch=z9hG4bK-reg{cseq:02d}"

    lines = [
        f"REGISTER sip:{domain} SIP/2.0",
        f"Via: {via}",
        "Max-Forwards: 70",
        f"From: {from_uri}",
        f"To: {to_uri}",
        f"Call-ID: {call_id}",
        f"CSeq: {cseq} REGISTER",
        f"Contact: {contact}",
        f"Expires: {expires}",
    ]
    if auth_header:
        lines.append(f"Authorization: {auth_header}")
    lines.append("Content-Length: 0")
    lines.append("\r\n")
    return "\r\n".join(lines).encode("utf-8")


def build_sip_401_unauthorized(
    via: str,
    from_hdr: str,
    to_hdr: str,
    call_id: str,
    cseq: int,
    realm: str = "ims.mnc001.mcc001.3gppnetwork.org",
    nonce: str = "dcd98b7102dd2f0e8b11d0f600bfb0c093",
    to_tag: str = "pcscf01",
) -> bytes:
    """Build SIP 401 Unauthorized response with IMS-AKA challenge."""
    if ";tag=" not in to_hdr:
        to_hdr = f"{to_hdr};tag={to_tag}"
    lines = [
        "SIP/2.0 401 Unauthorized",
        f"Via: {via}",
        f"From: {from_hdr}",
        f"To: {to_hdr}",
        f"Call-ID: {call_id}",
        f"CSeq: {cseq} REGISTER",
        f'WWW-Authenticate: Digest realm="{realm}", nonce="{nonce}", qop="auth", algorithm=AKAv1-MD5',
        "Content-Length: 0",
        "\r\n",
    ]
    return "\r\n".join(lines).encode("utf-8")


def build_sip_200_ok(
    via: str,
    from_hdr: str,
    to_hdr: str,
    call_id: str,
    cseq_str: str,
    to_tag: Optional[str] = None,
    contact: Optional[str] = None,
    sdp_body: Optional[str] = None,
) -> bytes:
    """Build SIP 200 OK response."""
    if to_tag and ";tag=" not in to_hdr:
        to_hdr = f"{to_hdr};tag={to_tag}"
    lines = [
        "SIP/2.0 200 OK",
        f"Via: {via}",
        f"From: {from_hdr}",
        f"To: {to_hdr}",
        f"Call-ID: {call_id}",
        f"CSeq: {cseq_str}",
    ]
    if contact:
        lines.append(f"Contact: {contact}")
    if sdp_body:
        lines.append("Content-Type: application/sdp")
        lines.append(f"Content-Length: {len(sdp_body)}")
        lines.append("")
        lines.append(sdp_body)
    else:
        lines.append("Content-Length: 0")
        lines.append("\r\n")
    return "\r\n".join(lines).encode("utf-8")


def build_sip_invite(
    calling_user: str,
    called_user: str,
    domain: str = "ims.mnc001.mcc001.3gppnetwork.org",
    call_id: str = "call-001@10.45.0.2",
    cseq: int = 101,
    contact_ip: str = "10.45.0.2",
    contact_port: int = 5060,
    from_tag: str = "invtag01",
    sdp_media_port: int = 49170,
) -> bytes:
    """Build SIP INVITE request with SDP offer for VoLTE/VoNR audio."""
    to_uri = f"<sip:{called_user}@{domain}>"
    from_uri = f"<sip:{calling_user}@{domain}>;tag={from_tag}"
    contact = f"<sip:{calling_user}@{contact_ip}:{contact_port}>"
    via = f"SIP/2.0/UDP {contact_ip}:{contact_port};branch=z9hG4bK-inv{cseq:02d}"

    sdp_lines = [
        "v=0",
        f"o={calling_user} 100 100 IN IP4 {contact_ip}",
        "s=-",
        f"c=IN IP4 {contact_ip}",
        "t=0 0",
        f"m=audio {sdp_media_port} RTP/AVP 0 8 96",
        "a=rtpmap:0 PCMU/8000",
        "a=rtpmap:8 PCMA/8000",
        "a=sendrecv",
    ]
    sdp_str = "\r\n".join(sdp_lines) + "\r\n"

    lines = [
        f"INVITE sip:{called_user}@{domain} SIP/2.0",
        f"Via: {via}",
        "Max-Forwards: 70",
        f"From: {from_uri}",
        f"To: {to_uri}",
        f"Call-ID: {call_id}",
        f"CSeq: {cseq} INVITE",
        f"Contact: {contact}",
        "Content-Type: application/sdp",
        f"Content-Length: {len(sdp_str)}",
        "",
        sdp_str,
    ]
    return "\r\n".join(lines).encode("utf-8")


def build_sip_183_session_progress(
    via: str,
    from_hdr: str,
    to_hdr: str,
    call_id: str,
    cseq: int = 101,
    rseq: int = 1,
    to_tag: str = "calltag02",
    server_ip: str = "127.0.0.26",
    server_port: int = 5060,
    sdp_media_port: int = 49172,
) -> bytes:
    """Build SIP 183 Session Progress response with SDP answer."""
    if ";tag=" not in to_hdr:
        to_hdr = f"{to_hdr};tag={to_tag}"
    contact = f"<sip:network@{server_ip}:{server_port}>"

    sdp_lines = [
        "v=0",
        f"o=network 200 200 IN IP4 {server_ip}",
        "s=-",
        f"c=IN IP4 {server_ip}",
        "t=0 0",
        f"m=audio {sdp_media_port} RTP/AVP 0 8 96",
        "a=rtpmap:0 PCMU/8000",
        "a=rtpmap:8 PCMA/8000",
        "a=sendrecv",
    ]
    sdp_str = "\r\n".join(sdp_lines) + "\r\n"

    lines = [
        "SIP/2.0 183 Session Progress",
        f"Via: {via}",
        f"From: {from_hdr}",
        f"To: {to_hdr}",
        f"Call-ID: {call_id}",
        f"CSeq: {cseq} INVITE",
        f"RSeq: {rseq}",
        f"Contact: {contact}",
        "Content-Type: application/sdp",
        f"Content-Length: {len(sdp_str)}",
        "",
        sdp_str,
    ]
    return "\r\n".join(lines).encode("utf-8")


def build_sip_prack(
    req_uri: str,
    via_ip: str,
    via_port: int,
    from_hdr: str,
    to_hdr: str,
    call_id: str,
    cseq: int = 102,
    rack_rseq: int = 1,
    rack_cseq: int = 101,
) -> bytes:
    """Build SIP PRACK request acknowledging provisional response."""
    via = f"SIP/2.0/UDP {via_ip}:{via_port};branch=z9hG4bK-prk{cseq:02d}"
    lines = [
        f"PRACK {req_uri} SIP/2.0",
        f"Via: {via}",
        "Max-Forwards: 70",
        f"From: {from_hdr}",
        f"To: {to_hdr}",
        f"Call-ID: {call_id}",
        f"CSeq: {cseq} PRACK",
        f"RAck: {rack_rseq} {rack_cseq} INVITE",
        "Content-Length: 0",
        "\r\n",
    ]
    return "\r\n".join(lines).encode("utf-8")


def build_sip_update(
    req_uri: str,
    via_ip: str,
    via_port: int,
    from_hdr: str,
    to_hdr: str,
    call_id: str,
    cseq: int = 103,
    contact: Optional[str] = None,
) -> bytes:
    """Build SIP UPDATE request."""
    via = f"SIP/2.0/UDP {via_ip}:{via_port};branch=z9hG4bK-upd{cseq:02d}"
    lines = [
        f"UPDATE {req_uri} SIP/2.0",
        f"Via: {via}",
        "Max-Forwards: 70",
        f"From: {from_hdr}",
        f"To: {to_hdr}",
        f"Call-ID: {call_id}",
        f"CSeq: {cseq} UPDATE",
    ]
    if contact:
        lines.append(f"Contact: {contact}")
    lines.append("Content-Length: 0")
    lines.append("\r\n")
    return "\r\n".join(lines).encode("utf-8")


def build_sip_180_ringing(
    via: str,
    from_hdr: str,
    to_hdr: str,
    call_id: str,
    cseq: int = 101,
    to_tag: str = "calltag02",
    contact: Optional[str] = None,
) -> bytes:
    """Build SIP 180 Ringing response."""
    if ";tag=" not in to_hdr:
        to_hdr = f"{to_hdr};tag={to_tag}"
    lines = [
        "SIP/2.0 180 Ringing",
        f"Via: {via}",
        f"From: {from_hdr}",
        f"To: {to_hdr}",
        f"Call-ID: {call_id}",
        f"CSeq: {cseq} INVITE",
    ]
    if contact:
        lines.append(f"Contact: {contact}")
    lines.append("Content-Length: 0")
    lines.append("\r\n")
    return "\r\n".join(lines).encode("utf-8")


def build_sip_ack(
    req_uri: str,
    via_ip: str,
    via_port: int,
    from_hdr: str,
    to_hdr: str,
    call_id: str,
    cseq: int = 101,
) -> bytes:
    """Build SIP ACK request."""
    via = f"SIP/2.0/UDP {via_ip}:{via_port};branch=z9hG4bK-ack{cseq:02d}"
    lines = [
        f"ACK {req_uri} SIP/2.0",
        f"Via: {via}",
        "Max-Forwards: 70",
        f"From: {from_hdr}",
        f"To: {to_hdr}",
        f"Call-ID: {call_id}",
        f"CSeq: {cseq} ACK",
        "Content-Length: 0",
        "\r\n",
    ]
    return "\r\n".join(lines).encode("utf-8")


def build_sip_bye(
    req_uri: str,
    via_ip: str,
    via_port: int,
    from_hdr: str,
    to_hdr: str,
    call_id: str,
    cseq: int = 104,
) -> bytes:
    """Build SIP BYE request."""
    via = f"SIP/2.0/UDP {via_ip}:{via_port};branch=z9hG4bK-bye{cseq:02d}"
    lines = [
        f"BYE {req_uri} SIP/2.0",
        f"Via: {via}",
        "Max-Forwards: 70",
        f"From: {from_hdr}",
        f"To: {to_hdr}",
        f"Call-ID: {call_id}",
        f"CSeq: {cseq} BYE",
        "Content-Length: 0",
        "\r\n",
    ]
    return "\r\n".join(lines).encode("utf-8")


def decode_sip_msg(raw: Union[bytes, str]) -> Dict[str, Any]:
    """Parse a SIP message into structured components."""
    if isinstance(raw, bytes):
        text = raw.decode("utf-8", errors="replace")
    else:
        text = raw

    lines = text.split("\r\n") if "\r\n" in text else text.split("\n")
    if not lines or not lines[0]:
        return {}

    first_line = lines[0].strip()
    is_response = first_line.startswith("SIP/2.0")
    method = ""
    status_code = 0
    reason_phrase = ""
    uri = ""

    if is_response:
        parts = first_line.split(" ", 2)
        if len(parts) >= 2:
            try:
                status_code = int(parts[1])
            except ValueError:
                status_code = 0
        if len(parts) >= 3:
            reason_phrase = parts[2]
    else:
        parts = first_line.split(" ", 2)
        if len(parts) >= 1:
            method = parts[0]
        if len(parts) >= 2:
            uri = parts[1]

    headers: Dict[str, str] = {}
    body_lines: List[str] = []
    header_section = True

    for line in lines[1:]:
        if header_section:
            if not line.strip():
                header_section = False
                continue
            if ":" in line:
                k, v = line.split(":", 1)
                headers[k.strip().lower()] = v.strip()
        else:
            body_lines.append(line)

    body = "\r\n".join(body_lines)
    cseq_raw = headers.get("cseq", "")
    cseq_num = 0
    cseq_method = ""
    if cseq_raw:
        cseq_parts = cseq_raw.split()
        if len(cseq_parts) >= 1:
            try:
                cseq_num = int(cseq_parts[0])
            except ValueError:
                pass
        if len(cseq_parts) >= 2:
            cseq_method = cseq_parts[1]

    return {
        "is_response": is_response,
        "method": method or cseq_method,
        "status_code": status_code,
        "reason_phrase": reason_phrase,
        "uri": uri,
        "first_line": first_line,
        "headers": headers,
        "call_id": headers.get("call-id", ""),
        "cseq_num": cseq_num,
        "cseq_method": cseq_method,
        "from": headers.get("from", ""),
        "to": headers.get("to", ""),
        "via": headers.get("via", ""),
        "contact": headers.get("contact", ""),
        "body": body,
    }
