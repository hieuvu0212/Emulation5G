"""4G LTE / VoLTE Proxy-Call Session Control Function (P-CSCF) Entity (RFC 3261 / TS 23.228 / TS 29.214).

Handles:
- SIP RFC 3261 codecs & IMS-AKA registration (REGISTER -> 401 Unauthorized -> REGISTER -> 200 OK)
- Diameter Rx (TS 29.214) client towards PCRF (AAR / AAA)
- SIP call progression (INVITE -> 183 Session Progress -> PRACK -> 200 OK -> UPDATE -> 200 OK -> 180 Ringing -> 200 OK -> ACK)
- SIP call teardown (BYE -> 200 OK)
"""

import asyncio
import logging
import struct
import time
from typing import Any, Dict, List, Optional, Tuple, Union

from emu5g.epc.diameter import (
    APP_RX,
    CMD_AA,
    DIAMETER_SUCCESS,
    build_rx_aar,
    build_rx_str,
    decode_rx_aar,
)
from emu5g.epc.sip import (
    build_sip_180_ringing,
    build_sip_183_session_progress,
    build_sip_200_ok,
    build_sip_401_unauthorized,
    build_sip_ack,
    build_sip_bye,
    build_sip_invite,
    build_sip_prack,
    build_sip_register,
    build_sip_update,
    decode_sip_msg,
)

logger = logging.getLogger(__name__)


class _PcscfUdpProtocol(asyncio.DatagramProtocol):
    def __init__(self, node: "PcscfNode") -> None:
        self.node = node

    def datagram_received(self, data: bytes, addr: Tuple[str, int]) -> None:
        self.node.on_udp_datagram(data, addr)


class PcscfNode:
    """4G VoLTE P-CSCF / S-CSCF entity."""

    DEFAULT_IP = "127.0.0.26"

    def __init__(
        self,
        ip: str = DEFAULT_IP,
        sip_udp_port: int = 5060,
        sip_tcp_port: int = 5060,
        rx_port: int = 3868,
        pcscf_id: int = 1,
        pcrf_ip: str = "127.0.0.25",
        pcrf_rx_port: int = 3869,
        trace_callback: Optional[Any] = None,
        local_clock: Optional[Any] = None,
        on_invite_callback: Optional[Any] = None,
        on_bye_callback: Optional[Any] = None,
        pcf_url: Optional[str] = None,
    ) -> None:
        self.ip = ip
        self.sip_udp_port = sip_udp_port
        self.sip_tcp_port = sip_tcp_port
        self.rx_port = rx_port
        self.pcscf_id = pcscf_id
        self.pcrf_ip = pcrf_ip
        self.pcrf_rx_port = pcrf_rx_port
        self.trace_callback = trace_callback
        self.local_clock = local_clock
        self.on_invite_callback = on_invite_callback
        self.on_bye_callback = on_bye_callback
        self.pcf_url = pcf_url

        self._sip_tcp_server: Optional[asyncio.Server] = None
        self._rx_server: Optional[asyncio.Server] = None
        self._sip_udp_transport: Optional[asyncio.DatagramTransport] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self.is_running: bool = False
        self.active_connections: List[asyncio.StreamWriter] = []
        self._client_tasks: set[asyncio.Task] = set()

        self.sessions: Dict[str, Dict[str, Any]] = {}
        self.registered_users: Dict[str, Tuple[str, int]] = {}
        self.call_active: bool = False
        self.call_terminated: bool = False

    async def start(self) -> None:
        """Start listening on P-CSCF interfaces."""
        if self.is_running:
            return

        loop = asyncio.get_running_loop()
        self._loop = loop

        # 1. SIP TCP Server
        self._sip_tcp_server = await asyncio.start_server(
            self._handle_sip_conn, host=self.ip, port=self.sip_tcp_port
        )
        if self.sip_tcp_port == 0 and self._sip_tcp_server.sockets:
            self.sip_tcp_port = self._sip_tcp_server.sockets[0].getsockname()[1]

        # 2. Rx Diameter TCP Server (if acts as server)
        self._rx_server = await asyncio.start_server(
            self._handle_rx_conn, host=self.ip, port=self.rx_port
        )
        if self.rx_port == 0 and self._rx_server.sockets:
            self.rx_port = self._rx_server.sockets[0].getsockname()[1]

        # 3. SIP UDP Endpoint
        t_sip, _ = await loop.create_datagram_endpoint(
            lambda: _PcscfUdpProtocol(self),
            local_addr=(self.ip, self.sip_udp_port),
        )
        self._sip_udp_transport = t_sip
        if self.sip_udp_port == 0:
            self.sip_udp_port = t_sip.get_extra_info("sockname")[1]

        self.is_running = True
        logger.info(
            f"P-CSCF#{self.pcscf_id} started on {self.ip} (SIP UDP:{self.sip_udp_port}, SIP TCP:{self.sip_tcp_port}, Rx:{self.rx_port})"
        )

    async def stop(self) -> None:
        """Gracefully stop P-CSCF servers and transports."""
        self.is_running = False

        for t in list(self._client_tasks):
            if not t.done():
                t.cancel()
        if self._client_tasks:
            await asyncio.gather(*self._client_tasks, return_exceptions=True)
            self._client_tasks.clear()

        for w in list(self.active_connections):
            try:
                w.close()
                await asyncio.wait_for(w.wait_closed(), timeout=0.2)
            except asyncio.TimeoutError:
                logger.warning(f"P-CSCF#{self.pcscf_id}: active connection wait_closed timed out")
            except Exception as e:
                logger.warning(f"P-CSCF#{self.pcscf_id}: active connection close error: {e}")
        self.active_connections.clear()

        if self._sip_tcp_server:
            self._sip_tcp_server.close()
            try:
                await asyncio.wait_for(self._sip_tcp_server.wait_closed(), timeout=0.5)
            except Exception:
                pass
            self._sip_tcp_server = None

        if self._rx_server:
            self._rx_server.close()
            try:
                await asyncio.wait_for(self._rx_server.wait_closed(), timeout=0.5)
            except Exception:
                pass
            self._rx_server = None

        if self._sip_udp_transport:
            self._sip_udp_transport.close()
            self._sip_udp_transport = None
        await asyncio.sleep(0.05)

        logger.info(f"P-CSCF#{self.pcscf_id} stopped")

    def _emit_sip_trace(
        self,
        src: str,
        dst: str,
        name: str,
        raw: bytes,
        src_ip: Optional[str] = None,
        src_port: Optional[int] = None,
        dst_ip: Optional[str] = None,
        dst_port: Optional[int] = None,
    ) -> None:
        if not self.trace_callback:
            return
        ts = self.local_clock.now_ms() if self.local_clock else int(time.time() * 1000)
        evt = {
            "proto": "sip",
            "src": src,
            "dst": dst,
            "raw_hex": raw.hex(),
            "ts_sim_ms": ts,
            "name": name,
        }
        if dst_ip and dst_port:
            s_ip = src_ip or self.ip
            s_port = src_port if src_port is not None else self.sip_udp_port
            evt["l4"] = {"src": f"{s_ip}:{s_port}", "dst": f"{dst_ip}:{dst_port}"}
        self.trace_callback(evt)

    def _emit_rx_trace(self, src: str, dst: str, name: str, raw: bytes) -> None:
        if not self.trace_callback:
            return
        ts = self.local_clock.now_ms() if self.local_clock else int(time.time() * 1000)
        self.trace_callback({
            "proto": "diameter",
            "src": src,
            "dst": dst,
            "raw_hex": raw.hex(),
            "ts_sim_ms": ts,
            "name": name,
        })

    def on_udp_datagram(self, data: bytes, addr: Tuple[str, int]) -> None:
        try:
            dec = decode_sip_msg(data)
        except Exception as e:
            logger.debug(f"P-CSCF: failed to decode SIP: {e}")
            return

        method = dec.get("method")
        call_id = dec.get("call_id", "")

        if method == "REGISTER":
            if "authorization" not in dec.get("headers", {}):
                resp_401 = build_sip_401_unauthorized(
                    via=dec["via"],
                    from_hdr=dec["from"],
                    to_hdr=dec["to"],
                    call_id=call_id,
                    cseq=dec.get("cseq_num", 1),
                    realm="ims.mnc001.mcc001.3gppnetwork.org",
                    nonce="11223344556677889900aabbccddeeff",
                )
                self._emit_sip_trace(
                    "P-CSCF", "UE", "401 Unauthorized", resp_401,
                    src_ip=self.ip, src_port=self.sip_udp_port, dst_ip=addr[0], dst_port=addr[1],
                )
                if self._sip_udp_transport:
                    self._sip_udp_transport.sendto(resp_401, addr)
            else:
                resp_200 = build_sip_200_ok(
                    via=dec["via"],
                    from_hdr=dec["from"],
                    to_hdr=dec["to"],
                    call_id=call_id,
                    cseq_str=f"{dec.get('cseq_num', 2)} REGISTER",
                    to_tag="pcscf01",
                    contact=dec.get("contact", "<sip:001010000000001@10.45.0.2:5060>"),
                )
                self._emit_sip_trace(
                    "P-CSCF", "UE", "200 OK", resp_200,
                    src_ip=self.ip, src_port=self.sip_udp_port, dst_ip=addr[0], dst_port=addr[1],
                )
                if self._sip_udp_transport:
                    self._sip_udp_transport.sendto(resp_200, addr)
                self.registered_users[dec.get("from_uri", "001010000000001")] = addr

        elif method == "INVITE":
            self.sessions[call_id] = {
                "addr": addr,
                "dec": dec,
                "invite_cseq": dec.get("cseq_num", 101),
                "from": dec["from"],
                "to": dec["to"],
                "via": dec["via"],
            }
            if self._loop and self._loop.is_running():
                t = self._loop.create_task(self._handle_invite_async(call_id, addr, dec))
                self._client_tasks.add(t)
                t.add_done_callback(self._client_tasks.discard)

        elif method == "PRACK":
            prack_200 = build_sip_200_ok(
                via=dec["via"],
                from_hdr=dec["from"],
                to_hdr=dec["to"],
                call_id=call_id,
                cseq_str=f"{dec.get('cseq_num', 102)} PRACK",
                to_tag="calltag02",
            )
            self._emit_sip_trace(
                "P-CSCF", "UE", "200 OK", prack_200,
                src_ip=self.ip, src_port=self.sip_udp_port, dst_ip=addr[0], dst_port=addr[1],
            )
            if self._sip_udp_transport:
                self._sip_udp_transport.sendto(prack_200, addr)

        elif method == "UPDATE":
            upd_200 = build_sip_200_ok(
                via=dec["via"],
                from_hdr=dec["from"],
                to_hdr=dec["to"],
                call_id=call_id,
                cseq_str=f"{dec.get('cseq_num', 103)} UPDATE",
                to_tag="calltag02",
            )
            self._emit_sip_trace(
                "P-CSCF", "UE", "200 OK", upd_200,
                src_ip=self.ip, src_port=self.sip_udp_port, dst_ip=addr[0], dst_port=addr[1],
            )
            if self._sip_udp_transport:
                self._sip_udp_transport.sendto(upd_200, addr)

            ringing = build_sip_180_ringing(
                via=dec["via"],
                from_hdr=dec["from"],
                to_hdr=dec["to"],
                call_id=call_id,
            )
            self._emit_sip_trace(
                "P-CSCF", "UE", "180 Ringing", ringing,
                src_ip=self.ip, src_port=self.sip_udp_port, dst_ip=addr[0], dst_port=addr[1],
            )
            if self._sip_udp_transport:
                self._sip_udp_transport.sendto(ringing, addr)

            ctx = self.sessions.get(call_id, {})
            inv_200 = build_sip_200_ok(
                via=dec["via"],
                from_hdr=dec["from"],
                to_hdr=dec["to"],
                call_id=call_id,
                cseq_str=f"{ctx.get('invite_cseq', 101)} INVITE",
                to_tag="calltag02",
            )
            self._emit_sip_trace(
                "P-CSCF", "UE", "200 OK", inv_200,
                src_ip=self.ip, src_port=self.sip_udp_port, dst_ip=addr[0], dst_port=addr[1],
            )
            if self._sip_udp_transport:
                self._sip_udp_transport.sendto(inv_200, addr)

        elif method == "ACK":
            self.call_active = True

        elif method == "BYE":
            bye_200 = build_sip_200_ok(
                via=dec["via"],
                from_hdr=dec["from"],
                to_hdr=dec["to"],
                call_id=call_id,
                cseq_str=f"{dec.get('cseq_num', 104)} BYE",
                to_tag="calltag02",
            )
            self._emit_sip_trace(
                "P-CSCF", "UE", "200 OK", bye_200,
                src_ip=self.ip, src_port=self.sip_udp_port, dst_ip=addr[0], dst_port=addr[1],
            )
            if self._sip_udp_transport:
                self._sip_udp_transport.sendto(bye_200, addr)
            self.call_active = False
            self.call_terminated = True
            if self._loop and self._loop.is_running():
                t = self._loop.create_task(self._handle_bye_async(call_id, addr, dec))
                self._client_tasks.add(t)
                t.add_done_callback(self._client_tasks.discard)

    async def _handle_invite_async(self, call_id: str, addr: Tuple[str, int], dec: Dict[str, Any]) -> None:
        try:
            if self.on_invite_callback:
                res = self.on_invite_callback(call_id, dec)
                if asyncio.iscoroutine(res):
                    await res
            elif self.pcf_url and (not self.pcrf_rx_port or addr[0] == "127.0.0.7" or "NR" in str(dec.get("headers", {}).get("p-access-network-info", "")).upper()):
                if call_id in self.sessions:
                    self.sessions[call_id]['use_n5'] = True
                import re as _re
                import aiohttp
                from_uri = dec.get("from_uri", "001010000000001")
                supi = from_uri if from_uri.startswith("imsi-") else f"imsi-{from_uri}"
                ue_ip = None
                for hdr_k in ("contact", "via"):
                    m_ip = _re.search(r"([0-9]+\.[0-9]+\.[0-9]+\.[0-9]+)", str(dec.get(hdr_k, "")))
                    if m_ip:
                        ue_ip = m_ip.group(1)
                        break
                async with aiohttp.ClientSession(connector=aiohttp.TCPConnector(force_close=True)) as sess:
                    async with sess.post(
                        f"{self.pcf_url}/npcf-policyauthorization/v1/app-sessions",
                        json={
                            "supi": supi,
                            "pduSessionId": 1,
                            "ueIp": ue_ip,
                            "medType": "AUDIO",
                            "fiveQi": 1,
                            "qfi": 2,
                            "gbrKbps": 64,
                            "dlMbps": 64,
                            "ulMbps": 64,
                        },
                        timeout=aiohttp.ClientTimeout(total=5.0),
                    ) as resp:
                        loc = resp.headers.get("Location")
                        data_resp = await resp.json() if resp.status in (200, 201) else {}
                        if call_id in self.sessions:
                            self.sessions[call_id]["app_session_location"] = loc or f"/npcf-policyauthorization/v1/app-sessions/{data_resp.get('appSessionId', '')}"
                await asyncio.sleep(0.15)
            else:
                import re as _re
                ue_ip = None
                for hdr_k in ("contact", "via"):
                    m_ip = _re.search(r"([0-9]+\.[0-9]+\.[0-9]+\.[0-9]+)", str(dec.get(hdr_k, "")))
                    if m_ip:
                        ue_ip = m_ip.group(1)
                        break
                reader, writer = await asyncio.open_connection(self.pcrf_ip, self.pcrf_rx_port)
                aar = build_rx_aar(session_id=f"pcscf;{call_id}", bandwidth_kbps=64, media_type=0, ue_ip=ue_ip)
                self._emit_rx_trace("P-CSCF", "PCRF", "AAR", aar)
                writer.write(aar)
                await writer.drain()

                hdr = await reader.read(4)
                if hdr and len(hdr) == 4:
                    msg_len = int.from_bytes(hdr[1:4], "big")
                    rest = await reader.readexactly(msg_len - 4)
                    aaa = hdr + rest

                writer.close()
                try:
                    await writer.wait_closed()
                except Exception:
                    pass

            # Allow dedicated bearer setup to complete over GTP/S1AP/RRC before 183 Session Progress
            await asyncio.sleep(0.30)
            if self.sessions.get(call_id, {}).get("use_n5") and self.pcrf_rx_port:
                # 5G INVITE during dual-mode EPS fallback may already have transitioned to 4G; only reply if still active N5
                pass

            sip_183 = build_sip_183_session_progress(
                via=dec["via"],
                from_hdr=dec["from"],
                to_hdr=dec["to"],
                call_id=call_id,
            )
            self._emit_sip_trace(
                "P-CSCF", "UE", "183 Session Progress", sip_183,
                src_ip=self.ip, src_port=self.sip_udp_port, dst_ip=addr[0], dst_port=addr[1],
            )
            if self._sip_udp_transport:
                self._sip_udp_transport.sendto(sip_183, addr)
        except Exception as e:
            logger.error(f"P-CSCF error in invite async: {e}")


    async def _handle_bye_async(self, call_id: str, addr: Tuple[str, int], dec: Dict[str, Any]) -> None:
        try:
            if self.on_bye_callback:
                res = self.on_bye_callback(call_id, dec)
                if asyncio.iscoroutine(res):
                    await res
            elif self.pcf_url and self.sessions.get(call_id, {}).get('use_n5', not self.pcrf_rx_port):
                import aiohttp
                sess_ctx = self.sessions.get(call_id, {})
                loc = sess_ctx.get("app_session_location")
                if loc:
                    target_url = f"{self.pcf_url}{loc}"
                    async with aiohttp.ClientSession(connector=aiohttp.TCPConnector(force_close=True)) as sess:
                        async with sess.delete(target_url, timeout=aiohttp.ClientTimeout(total=5.0)) as resp:
                            await resp.read()
            else:
                import re as _re
                ue_ip = None
                for hdr_k in ("contact", "via"):
                    m_ip = _re.search(r"([0-9]+\.[0-9]+\.[0-9]+\.[0-9]+)", str(dec.get(hdr_k, "")))
                    if m_ip:
                        ue_ip = m_ip.group(1)
                        break
                reader, writer = await asyncio.open_connection(self.pcrf_ip, self.pcrf_rx_port)
                rx_str = build_rx_str(session_id=f"pcscf;{call_id}", termination_cause=1, hbid=12, eeid=22, ue_ip=ue_ip)
                self._emit_rx_trace("P-CSCF", "PCRF", "STR", rx_str)
                writer.write(rx_str)
                await writer.drain()

                hdr = await reader.read(4)
                if hdr and len(hdr) == 4:
                    msg_len = int.from_bytes(hdr[1:4], "big")
                    rest = await reader.readexactly(msg_len - 4)
                    _ = hdr + rest

                writer.close()
                try:
                    await writer.wait_closed()
                except Exception:
                    pass
        except Exception as e:
            logger.error(f"P-CSCF error in bye async: {e}")

    async def _handle_sip_conn(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        pass

    async def _handle_rx_conn(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        pass
