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


class _SipUeUdpProto:
    """Asyncio DatagramProtocol adapter for SipUeClient."""
    def __init__(self, client: "SipUeClient") -> None:
        self.client = client

    def connection_made(self, transport: Any) -> None:
        pass

    def datagram_received(self, data: bytes, addr: Tuple[str, int]) -> None:
        self.client.on_datagram(data, addr)

    def error_received(self, exc: Exception) -> None:
        pass

    def connection_lost(self, exc: Optional[Exception]) -> None:
        pass


class UePduTransport:
    """User-Plane SIP transport routing UDP/IPv4 packets through 5G UePduManager DRB."""

    is_direct_udp: bool = False

    def __init__(self, ue_pdu: Any, pdu_session_id: int = 1, local_port: int = 5060) -> None:
        self.ue_pdu = ue_pdu
        self.pdu_session_id = pdu_session_id
        self.local_port = local_port
        self._on_datagram: Optional[Any] = None

    async def start(self, pcscf_ip: str, pcscf_port: int, on_datagram: Any) -> int:
        self._on_datagram = on_datagram

        def _handle_dl(pdu_id: int, qfi: int, ip_info: Dict[str, Any], udp_info: Dict[str, Any]) -> None:
            if pdu_id == self.pdu_session_id and self._on_datagram:
                self._on_datagram(udp_info["payload"], (ip_info["src_ip"], udp_info["src_port"]))

        self.ue_pdu.on_dl_udp = _handle_dl
        return self.local_port

    def send(self, data: bytes, addr: Tuple[str, int]) -> None:
        self.ue_pdu.send_udp_over_drb(
            pdu_session_id=self.pdu_session_id,
            dst_ip=addr[0],
            src_port=self.local_port,
            dst_port=addr[1],
            udp_payload=data,
        )

    def stop(self) -> None:
        if getattr(self.ue_pdu, "on_dl_udp", None) is not None:
            self.ue_pdu.on_dl_udp = None


class SipUeClient:
    """Real UDP SIP client reusable across 4G VoLTE and 5G VoNR UEs."""

    def __init__(
        self,
        imsi: str = "001010000000001",
        ue_ip: str = "10.45.0.2",
        domain: str = "ims.mnc001.mcc001.3gppnetwork.org",
        local_ip: str = "127.0.0.11",
        trace_callback: Optional[Any] = None,
        local_clock: Optional[Any] = None,
        transport: Optional[Any] = None,
    ) -> None:
        self.imsi = imsi
        self.ue_ip = ue_ip
        self.domain = domain
        self.local_ip = local_ip
        self.trace_callback = trace_callback
        self.local_clock = local_clock
        self.up_transport: Optional[Any] = transport
        self._transport: Any = None
        self._pcscf_addr: Optional[Tuple[str, int]] = None
        self.sip_port: int = 0
        self.sip_registered: bool = False
        self.call_connected: bool = False
        self.call_closed: bool = False
        self.call_id: str = f"call-001@{ue_ip}"
        self.called_user: str = "001010000000002"

    def _emit(self, name: str, raw: bytes) -> None:
        if self.up_transport is not None or not self.trace_callback:
            return
        import time as _time
        ts = self.local_clock.now_ms() if self.local_clock else int(_time.time() * 1000)
        self.trace_callback({
            "proto": "sip",
            "src": "UE",
            "dst": "P-CSCF",
            "raw_hex": raw.hex(),
            "ts_sim_ms": ts,
            "name": name,
        })

    async def start(self, pcscf_ip: str, pcscf_port: int) -> None:
        self._pcscf_addr = (pcscf_ip, pcscf_port)
        if self.up_transport is not None:
            self.sip_port = await self.up_transport.start(pcscf_ip, pcscf_port, self.on_datagram)
            self._transport = self.up_transport
            return
        import asyncio as _asyncio
        loop = _asyncio.get_running_loop()
        t, _ = await loop.create_datagram_endpoint(
            lambda: _SipUeUdpProto(self),
            local_addr=(self.local_ip, 0),
        )
        self._transport = t
        self.sip_port = t.get_extra_info("sockname")[1]

    def _send_sip(self, data: bytes, addr: Tuple[str, int]) -> None:
        if self.up_transport is not None:
            self.up_transport.send(data, addr)
        elif self._transport is not None:
            self._transport.sendto(data, addr)

    def stop(self) -> None:
        if self.up_transport is not None:
            self.up_transport.stop()
            self._transport = None
        elif self._transport:
            self._transport.close()
            self._transport = None

    def register(self) -> None:
        assert self._pcscf_addr is not None and self._transport is not None
        reg = build_sip_register(
            user_uri=self.imsi,
            domain=self.domain,
            call_id=f"reg-001@{self.ue_ip}",
            cseq=1,
            contact_ip=self.ue_ip,
            contact_port=self.sip_port,
        )
        self._emit("REGISTER", reg)
        self._send_sip(reg, self._pcscf_addr)

    def start_call(self, called_user: str = "001010000000002") -> None:
        self.called_user = called_user
        assert self._pcscf_addr is not None and self._transport is not None
        inv = build_sip_invite(
            calling_user=self.imsi,
            called_user=called_user,
            cseq=101,
            call_id=self.call_id,
            contact_ip=self.ue_ip,
            contact_port=self.sip_port,
        )
        self._emit("INVITE", inv)
        self._send_sip(inv, self._pcscf_addr)

    def end_call(self, called_user: Optional[str] = None) -> None:
        cu = called_user or self.called_user
        assert self._pcscf_addr is not None and self._transport is not None
        bye = build_sip_bye(
            req_uri=f"sip:{cu}@{self._pcscf_addr[0]}:{self._pcscf_addr[1]}",
            via_ip=self.ue_ip,
            via_port=self.sip_port,
            from_hdr=f"<sip:{self.imsi}@{self.domain}>;tag=invtag01",
            to_hdr=f"<sip:{cu}@{self.domain}>;tag=calltag02",
            call_id=self.call_id,
            cseq=104,
        )
        self._emit("BYE", bye)
        self._send_sip(bye, self._pcscf_addr)

    def on_datagram(self, data: bytes, addr: Tuple[str, int]) -> None:
        try:
            dec = decode_sip_msg(data)
        except Exception:
            return
        status = dec.get("status_code")
        cseq_method = dec.get("cseq_method", "")
        if status == 401:
            reg2 = build_sip_register(
                user_uri=self.imsi,
                domain=self.domain,
                call_id=dec.get("call_id", f"reg-001@{self.ue_ip}"),
                cseq=2,
                auth_header='Digest response="6629fae49393a05397450978507c4ef1"',
                contact_ip=self.ue_ip,
                contact_port=self.sip_port,
            )
            self._emit("REGISTER", reg2)
            if self._transport:
                self._send_sip(reg2, addr)
        elif status == 200 and cseq_method == "REGISTER":
            self.sip_registered = True
        elif status == 183:
            prack = build_sip_prack(
                req_uri=f"sip:{self.called_user}@{addr[0]}:{addr[1]}",
                via_ip=self.ue_ip,
                via_port=self.sip_port,
                from_hdr=f"<sip:{self.imsi}@{self.domain}>;tag=invtag01",
                to_hdr=f"<sip:{self.called_user}@{self.domain}>;tag=calltag02",
                call_id=self.call_id,
            )
            self._emit("PRACK", prack)
            if self._transport:
                self._send_sip(prack, addr)
        elif status == 200 and cseq_method == "PRACK":
            update = build_sip_update(
                req_uri=f"sip:{self.called_user}@{addr[0]}:{addr[1]}",
                via_ip=self.ue_ip,
                via_port=self.sip_port,
                from_hdr=f"<sip:{self.imsi}@{self.domain}>;tag=invtag01",
                to_hdr=f"<sip:{self.called_user}@{self.domain}>;tag=calltag02",
                call_id=self.call_id,
            )
            self._emit("UPDATE", update)
            if self._transport:
                self._send_sip(update, addr)
        elif status == 200 and cseq_method == "INVITE":
            ack = build_sip_ack(
                req_uri=f"sip:{self.called_user}@{addr[0]}:{addr[1]}",
                via_ip=self.ue_ip,
                via_port=self.sip_port,
                from_hdr=f"<sip:{self.imsi}@{self.domain}>;tag=invtag01",
                to_hdr=f"<sip:{self.called_user}@{self.domain}>;tag=calltag02",
                call_id=self.call_id,
            )
            self._emit("ACK", ack)
            if self._transport:
                self._send_sip(ack, addr)
            self.call_connected = True
        elif status == 200 and cseq_method == "BYE":
            self.call_closed = True
            self.call_connected = False
