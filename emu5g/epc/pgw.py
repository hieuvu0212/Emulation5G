"""4G LTE Packet Data Network Gateway (PGW) Network Function (TS 23.401 / TS 29.274 / TS 29.212).

Task T7.1 & T7.2b:
- Binds to IP loopback 127.0.0.23.
- Interfaces:
  - S5/S8-C: UDP 2123 (GTPv2-C towards SGW)
  - S5/S8-U: UDP 2152 (GTPv1-U user plane towards SGW)
  - Gx: TCP 3868 (Diameter Gx towards PCRF)
- Allocates UE IPv4 addresses (PAA) on GTPv2-C S5-C Create Session Request and tracks PDN sessions.
"""

from __future__ import annotations

import asyncio
import logging
import struct
import time
from emu5g.gtpu.codec import decode_gtpu, encode_gtpu
from emu5g.ue.ip import IP_PROTO_UDP, build_ipv4_packet, build_udp_datagram, parse_ipv4_packet, parse_udp_datagram
from typing import Any, Callable, Dict, List, Optional, Tuple

from emu5g.epc.diameter import DIAMETER_SUCCESS, build_gx_raa, decode_gx_rar
from emu5g.epc.gtpv2 import (
    CAUSE_REQUEST_ACCEPTED,
    IFACE_S5_S8_PGW_GTP_C,
    IFACE_S5_S8_PGW_GTP_U,
    IE_BEARER_CONTEXT,
    IE_EBI,
    IE_F_TEID,
    IE_IMSI,
    MSG_CREATE_SESSION_REQUEST,
    MSG_CREATE_SESSION_RESPONSE,
    MSG_DELETE_SESSION_REQUEST,
    MSG_DELETE_SESSION_RESPONSE,
    build_create_bearer_request,
    build_delete_bearer_request,
    build_gtpv2_msg,
    decode_f_teid_ie,
    decode_imsi_ie,
    make_bearer_context_ie,
    make_cause_ie,
    make_ebi_ie,
    make_f_teid_ie,
    make_paa_ie,
    parse_gtpv2_msg,
)

logger = logging.getLogger(__name__)


class _PgwUdpProtocol(asyncio.DatagramProtocol):
    def __init__(self, node: "PgwNode", iface: str) -> None:
        self.node = node
        self.iface = iface

    def datagram_received(self, data: bytes, addr: Tuple[str, int]) -> None:
        self.node.on_udp_datagram(self.iface, data, addr)


class PgwNode:
    """4G Packet Data Network Gateway (PGW)."""

    DEFAULT_IP = "127.0.0.23"

    def __init__(
        self,
        ip: str = DEFAULT_IP,
        s5c_port: int = 2123,
        s5u_port: int = 2152,
        gx_port: int = 3868,
        sgi_port: int = 0,
        pgw_id: int = 1,
        sgw_ip: str = "127.0.0.22",
        sgw_s5c_port: int = 2123,
        sgw_s5u_port: Optional[int] = None,
        trace_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
        local_clock: Optional[Any] = None,
    ) -> None:
        self.ip = ip
        self.s5c_port = s5c_port
        self.s5u_port = s5u_port
        self.gx_port = gx_port
        self.sgi_port = sgi_port
        self.pgw_id = pgw_id
        self.sgw_ip = sgw_ip
        self.sgw_s5c_port = sgw_s5c_port
        self.sgw_s5u_port = sgw_s5u_port
        self.trace_callback = trace_callback
        self.local_clock = local_clock

        self._s5c_transport: Optional[asyncio.DatagramTransport] = None
        self._s5u_transport: Optional[asyncio.DatagramTransport] = None
        self._sgi_transport: Optional[asyncio.DatagramTransport] = None
        self._gx_server: Optional[asyncio.Server] = None
        self.is_running: bool = False
        self.active_connections: List[asyncio.StreamWriter] = []
        self._client_tasks: set[asyncio.Task] = set()

        self._next_s5c_teid = 3001
        self._next_s5u_teid = 7001
        self._next_ue_ip_idx = 2
        self.sessions: Dict[int, Dict[str, Any]] = {}
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._sgi_udp_proxies: Dict[Tuple[str, int, str, int], asyncio.DatagramTransport] = {}

    async def start(self) -> None:
        """Start listening on PGW interfaces."""
        if self.is_running:
            return

        loop = asyncio.get_running_loop()
        self._loop = loop

        # 1. S5-C GTPv2-C Endpoint
        t5c, _ = await loop.create_datagram_endpoint(
            lambda: _PgwUdpProtocol(self, "S5-C"),
            local_addr=(self.ip, self.s5c_port),
        )
        self._s5c_transport = t5c
        if self.s5c_port == 0:
            self.s5c_port = t5c.get_extra_info("sockname")[1]

        # 2. S5-U GTPv1-U Endpoint
        t5u, _ = await loop.create_datagram_endpoint(
            lambda: _PgwUdpProtocol(self, "S5-U"),
            local_addr=(self.ip, self.s5u_port),
        )
        self._s5u_transport = t5u
        if self.s5u_port == 0:
            self.s5u_port = t5u.get_extra_info("sockname")[1]

        # 2b. External SGi UDP Endpoint
        tsgi, _ = await loop.create_datagram_endpoint(
            lambda: _PgwUdpProtocol(self, "SGi"),
            local_addr=(self.ip, self.sgi_port),
        )
        self._sgi_transport = tsgi
        if self.sgi_port == 0:
            self.sgi_port = tsgi.get_extra_info("sockname")[1]

        # 3. Gx TCP Server
        self._gx_server = await asyncio.start_server(
            self._handle_gx_conn, host=self.ip, port=self.gx_port
        )
        if self.gx_port == 0 and self._gx_server.sockets:
            self.gx_port = self._gx_server.sockets[0].getsockname()[1]

        self.is_running = True
        logger.info(
            f"PGW#{self.pgw_id} started on {self.ip} (S5-C:{self.s5c_port}, S5-U:{self.s5u_port}, Gx:{self.gx_port})"
        )

    async def stop(self) -> None:
        """Gracefully stop PGW servers and transports."""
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
                logger.warning(f"PGW#{self.pgw_id}: active connection wait_closed timed out")
            except Exception as e:
                logger.warning(f"PGW#{self.pgw_id}: active connection close error: {e}")
        self.active_connections.clear()

        if self._gx_server:
            self._gx_server.close()
            try:
                await asyncio.wait_for(self._gx_server.wait_closed(), timeout=0.5)
            except asyncio.TimeoutError:
                logger.warning(f"PGW#{self.pgw_id}: gx server wait_closed timed out")
            except Exception as e:
                logger.warning(f"PGW#{self.pgw_id}: gx server wait_closed error: {e}")
            self._gx_server = None

        if self._s5c_transport:
            self._s5c_transport.close()
            self._s5c_transport = None

        if self._s5u_transport:
            self._s5u_transport.close()
            self._s5u_transport = None
        if self._sgi_transport:
            self._sgi_transport.close()
            self._sgi_transport = None
        for pt in list(self._sgi_udp_proxies.values()):
            if not pt.is_closing():
                pt.close()
        self._sgi_udp_proxies.clear()
        await asyncio.sleep(0.05)

        logger.info(f"PGW#{self.pgw_id} stopped")

    async def _handle_gx_conn(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        cur_task = asyncio.current_task()
        if cur_task:
            self._client_tasks.add(cur_task)
        self.active_connections.append(writer)
        try:
            while self.is_running:
                hdr = await reader.read(4)
                if not hdr or len(hdr) < 4:
                    break
                msg_len = int.from_bytes(hdr[1:4], "big")
                rest = await reader.readexactly(msg_len - 4)
                full_pkt = hdr + rest

                rar_info = decode_gx_rar(full_pkt)
                sess_id = rar_info.get("session_id", "pgw;1")
                hbid = rar_info.get("hop_by_hop_id", 11)
                eeid = rar_info.get("end_to_end_id", 21)

                raa = build_gx_raa(session_id=sess_id, result_code=DIAMETER_SUCCESS, hbid=hbid, eeid=eeid)
                if self.trace_callback:
                    ts = self.local_clock.now_ms() if self.local_clock else int(time.time() * 1000)
                    self.trace_callback({
                        "proto": "diameter",
                        "src": "PGW",
                        "dst": "PCRF",
                        "raw_hex": raa.hex(),
                        "ts_sim_ms": ts,
                        "name": "RAA",
                    })
                writer.write(raa)
                await writer.drain()

                ue_ip = rar_info.get("framed_ip")
                sess = None
                if ue_ip:
                    for s in self.sessions.values():
                        if s.get("ue_ip") == ue_ip:
                            sess = s
                            break
                elif len(self.sessions) == 1:
                    sess = next(iter(self.sessions.values()))

                if rar_info.get("rule_remove"):
                    rem_rule = rar_info["rule_remove"]
                    ebi = None
                    if sess is not None:
                        ebi = sess.get("rules", {}).pop(rem_rule, None)
                    if ebi is not None:
                        self.trigger_delete_bearer(ebi=ebi, ue_ip=sess.get("ue_ip"))
                    else:
                        logger.warning(f"PGW: No active bearer mapped for removed rule '{rem_rule}' (ue_ip={ue_ip})")
                else:
                    if sess is None:
                        logger.warning(f"PGW: No session matching UE IP {ue_ip} for Gx rule install")
                        continue
                    rule_name = rar_info.get("rule_name") or "volte-voice"
                    qci = rar_info.get("qci") or 1
                    next_ebi = sess.get("next_dedicated_ebi", 6)
                    sess["next_dedicated_ebi"] = next_ebi + 1
                    sess.setdefault("rules", {})[rule_name] = next_ebi
                    sgw_s5c_teid = sess["sgw_s5c_teid"]
                    cb_req = build_create_bearer_request(
                        mme_s11_teid=sgw_s5c_teid,
                        seq=100,
                        ebi=next_ebi,
                        qci=qci,
                        sgw_s1u_teid=1002,
                        charging_id=9876,
                        linked_ebi=sess.get("ebi", 5),
                    )
                    self._emit_trace("CreateBearerRequest_S5", cb_req, (self.sgw_ip, self.sgw_s5c_port))
                    if self._s5c_transport:
                        self._s5c_transport.sendto(cb_req, (self.sgw_ip, self.sgw_s5c_port))
        except asyncio.IncompleteReadError:
            pass
        except Exception as e:
            logger.debug(f"PGW Gx error: {e}")
        finally:
            if cur_task:
                self._client_tasks.discard(cur_task)
            try:
                writer.close()
                await asyncio.wait_for(writer.wait_closed(), timeout=0.2)
            except Exception:
                pass
            if writer in self.active_connections:
                self.active_connections.remove(writer)

    def trigger_delete_bearer(self, ebi: int = 6, ue_ip: Optional[str] = None) -> None:
        """Trigger PGW-initiated dedicated bearer deactivation (TS 23.401 §5.4.4.2)."""
        sess = None
        if ue_ip:
            for s in self.sessions.values():
                if s.get("ue_ip") == ue_ip:
                    sess = s
                    break
        elif len(self.sessions) == 1:
            sess = next(iter(self.sessions.values()))
        if not sess:
            logger.warning(f"PGW: Cannot delete bearer ebi={ebi}, no matching session for ue_ip={ue_ip}")
            return
        sgw_s5c_teid = sess["sgw_s5c_teid"]
        db_req = build_delete_bearer_request(
            mme_s11_teid=sgw_s5c_teid,
            seq=101,
            ebi=ebi,
        )
        self._emit_trace("DeleteBearerRequest_S5", db_req, (self.sgw_ip, self.sgw_s5c_port))
        if self._s5c_transport:
            self._s5c_transport.sendto(db_req, (self.sgw_ip, self.sgw_s5c_port))

    def _emit_trace(self, name: str, raw: bytes, dst_addr: Tuple[str, int]) -> None:
        if not self.trace_callback:
            return
        ts = self.local_clock.now_ms() if self.local_clock else int(time.time() * 1000)
        self.trace_callback({
            "proto": "gtpv2",
            "src": f"pgw{self.pgw_id}",
            "dst": "sgw",
            "raw_hex": raw.hex(),
            "ts_sim_ms": ts,
            "name": name,
            "l4": {"src": f"{self.ip}:2123", "dst": f"{dst_addr[0]}:2123"},
        })

    def _forward_dl_to_sgw(self, sess: Dict[str, Any], ipv4_pkt: bytes) -> None:
        sgw_ip = sess.get("sgw_ip") or self.sgw_ip
        sgw_port = sess.get("sgw_s5u_port") or self.sgw_s5u_port or 2152
        sgw_teid = sess.get("sgw_s5u_teid")
        if not sgw_ip or not sgw_teid or not self._s5u_transport:
            return
        dl_gtp = encode_gtpu(teid=sgw_teid, payload=ipv4_pkt, qfi=None, is_dl=True)
        if self.trace_callback:
            ts = self.local_clock.now_ms() if self.local_clock else int(time.time() * 1000)
            self.trace_callback({
                "proto": "gtp",
                "src": f"pgw{self.pgw_id}",
                "dst": "sgw1",
                "raw_hex": dl_gtp.hex(),
                "ts_sim_ms": ts,
                "name": "GTP-U G-PDU (DL S5-U)",
                "udp_sport": self.s5u_port,
                "udp_dport": sgw_port,
                "l4": {"src": f"{self.ip}:{self.s5u_port}", "dst": f"{sgw_ip}:{sgw_port}"},
            })
        self._s5u_transport.sendto(dl_gtp, (sgw_ip, sgw_port))

    def _forward_ul_udp_via_sgi(
        self,
        sess: Dict[str, Any],
        ue_ip: str,
        ue_port: int,
        dst_ip: str,
        dst_port: int,
        payload: bytes,
    ) -> None:
        key = (ue_ip, ue_port, dst_ip, dst_port)
        existing = self._sgi_udp_proxies.get(key)
        if existing is not None and not existing.is_closing():
            existing.sendto(payload, (dst_ip, dst_port))
            return
        if not self._loop:
            return
        node = self

        class _PgwSgiProxy(asyncio.DatagramProtocol):
            def connection_made(self, transport: asyncio.BaseTransport) -> None:
                t_udp = transport  # type: ignore[assignment]
                node._sgi_udp_proxies[key] = t_udp
                t_udp.sendto(payload, (dst_ip, dst_port))

            def datagram_received(self, data: bytes, raddr: Tuple[str, int]) -> None:
                udp_pkt = build_udp_datagram(src_port=dst_port, dst_port=ue_port, payload=data, src_ip=dst_ip, dst_ip=ue_ip)
                ip_pkt = build_ipv4_packet(src_ip=dst_ip, dst_ip=ue_ip, proto=IP_PROTO_UDP, payload=udp_pkt)
                node._forward_dl_to_sgw(sess, ip_pkt)

        asyncio.ensure_future(
            self._loop.create_datagram_endpoint(_PgwSgiProxy, local_addr=(self.ip, 0))
        )

    def _handle_s5u_datagram(self, data: bytes, addr: Tuple[str, int]) -> None:
        try:
            gtp = decode_gtpu(data)
        except Exception:
            return
        teid = gtp["teid"]
        sess = next((s for s in self.sessions.values() if s.get("pgw_s5u_teid") == teid), None)
        if not sess:
            return
        sess["sgw_s5u_port"] = addr[1]
        sess["sgw_ip"] = addr[0]
        try:
            ip_info = parse_ipv4_packet(gtp["payload"])
            if ip_info.get("proto") == IP_PROTO_UDP:
                udp_info = parse_udp_datagram(ip_info["payload"])
                self._forward_ul_udp_via_sgi(
                    sess=sess,
                    ue_ip=ip_info["src_ip"],
                    ue_port=udp_info["src_port"],
                    dst_ip=ip_info["dst_ip"],
                    dst_port=udp_info["dst_port"],
                    payload=udp_info["payload"],
                )
        except Exception as exc:
            logger.debug(f"PGW#{self.pgw_id}: S5-U inner IP/UDP parse error: {exc}")

    def on_udp_datagram(self, iface: str, data: bytes, addr: Tuple[str, int]) -> None:
        """Process incoming UDP datagram on S5-C or S5-U."""
        if iface == "S5-C":
            self.handle_s5c_message(data, addr)
        elif iface == "S5-U":
            self._handle_s5u_datagram(data, addr)
        elif iface == "SGi":
            try:
                ip_info = parse_ipv4_packet(data)
            except Exception:
                return
            dst_ip = ip_info.get("dst_ip")
            sess = next((s for s in self.sessions.values() if s.get("ue_ip") == dst_ip), None)
            if sess:
                self._forward_dl_to_sgw(sess, data)

    def handle_s5c_message(self, data: bytes, addr: Tuple[str, int]) -> Optional[bytes]:
        """Handle GTPv2-C S5-C signaling from SGW over real UDP socket."""
        try:
            msg = parse_gtpv2_msg(data)
        except Exception as e:
            logger.error(f"PGW: Failed to parse S5-C GTPv2 message: {e}")
            return None

        msg_type = msg["msg_type"]
        seq = msg["seq"]
        rx_teid = msg["teid"]
        self.sgw_ip = addr[0]
        self.sgw_s5c_port = addr[1]

        if msg_type == MSG_CREATE_SESSION_REQUEST:
            imsi = "unknown"
            sgw_s5c_teid = 0
            ebi = 5
            sgw_s5u_teid = 0
            sgw_s5u_ip = addr[0]
            for ie in msg["ies"]:
                t = ie["type"]
                v = ie["val"]
                if t == IE_IMSI:
                    imsi = decode_imsi_ie(v)
                elif t == IE_F_TEID:
                    f_info = decode_f_teid_ie(v)
                    sgw_s5c_teid = f_info.get("teid", 0)
                elif t == IE_BEARER_CONTEXT:
                    bidx = 0
                    while bidx + 4 <= len(v):
                        bt = v[bidx]
                        bl = struct.unpack(">H", v[bidx + 1 : bidx + 3])[0]
                        bv = v[bidx + 4 : bidx + 4 + bl]
                        if bt == IE_EBI and bv:
                            ebi = bv[0] & 0x0F
                        elif bt == IE_F_TEID:
                            finfo = decode_f_teid_ie(bv)
                            if finfo.get("teid"):
                                sgw_s5u_teid = finfo["teid"]
                                sgw_s5u_ip = finfo.get("ipv4", addr[0])
                        bidx += 4 + bl

            pgw_s5c_teid = self._next_s5c_teid
            self._next_s5c_teid += 1
            pgw_s5u_teid = self._next_s5u_teid
            self._next_s5u_teid += 1
            ue_ip = f"10.45.0.{self._next_ue_ip_idx}"
            self._next_ue_ip_idx += 1

            self.sessions[pgw_s5c_teid] = {
                "imsi": imsi,
                "ebi": ebi,
                "ue_ip": ue_ip,
                "pgw_s5c_teid": pgw_s5c_teid,
                "pgw_s5u_teid": pgw_s5u_teid,
                "sgw_s5c_teid": sgw_s5c_teid,
                "sgw_s5u_teid": sgw_s5u_teid,
                "sgw_ip": sgw_s5u_ip,
                "state": "ACTIVE",
            }

            b_ctx = make_bearer_context_ie(
                make_ebi_ie(ebi)
                + make_cause_ie(CAUSE_REQUEST_ACCEPTED)
                + make_f_teid_ie(IFACE_S5_S8_PGW_GTP_U, pgw_s5u_teid, self.ip)
            )
            resp = build_gtpv2_msg(
                msg_type=MSG_CREATE_SESSION_RESPONSE,
                teid=sgw_s5c_teid,
                seq=seq,
                ies=[
                    make_cause_ie(CAUSE_REQUEST_ACCEPTED),
                    make_f_teid_ie(IFACE_S5_S8_PGW_GTP_C, pgw_s5c_teid, self.ip),
                    make_paa_ie(ue_ip),
                    b_ctx,
                ],
            )
            self._emit_trace("CreateSessionResponse_S5", resp, addr)
            if self._s5c_transport:
                self._s5c_transport.sendto(resp, addr)
            logger.info(f"PGW#{self.pgw_id}: Allocated IP {ue_ip} for IMSI={imsi}, S5-C TEID={pgw_s5c_teid}")
            return resp

        elif msg_type == MSG_DELETE_SESSION_REQUEST:
            sess = self.sessions.pop(rx_teid, None)
            sgw_teid = sess["sgw_s5c_teid"] if sess else 0
            resp = build_gtpv2_msg(
                msg_type=MSG_DELETE_SESSION_RESPONSE,
                teid=sgw_teid,
                seq=seq,
                ies=[make_cause_ie(CAUSE_REQUEST_ACCEPTED)],
            )
            self._emit_trace("DeleteSessionResponse_S5", resp, addr)
            if self._s5c_transport:
                self._s5c_transport.sendto(resp, addr)
            return resp

        return None
