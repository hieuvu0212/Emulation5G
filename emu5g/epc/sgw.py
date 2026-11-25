"""4G LTE Serving Gateway (SGW) Network Function (TS 23.401 / TS 29.274 / TS 29.281).

Task T7.1, T7.2b & T7.3a:
- Binds to IP loopback 127.0.0.22.
- Interfaces:
  - S11: UDP 2123 (GTPv2-C towards MME)
  - S5-C: UDP (GTPv2-C towards PGW when pgw_ip is configured)
  - S1-U / S5-U: UDP 2152 (GTPv1-U user plane towards eNodeB / PGW)
- Handles GTPv2-C:
  - Create Session Request / Response (S11 + optional S5-C to PGW)
  - Modify Bearer Request / Response (S11)
  - Delete Session Request / Response (S11 + optional S5-C to PGW)
  - Release Access Bearers Request / Response (S11)
  - Downlink Data Notification (S11)
"""

from __future__ import annotations

import asyncio
import logging
import socket
import struct
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

from emu5g.gtpu.codec import decode_gtpu, encode_gtpu

from emu5g.epc.gtpv2 import (
    CAUSE_CONTEXT_NOT_FOUND,
    CAUSE_REQUEST_ACCEPTED,
    IFACE_S11_MME_GTP_C,
    IFACE_S11_SGW_GTP_C,
    IFACE_S1_U_ENB_GTP_U,
    IFACE_S1_U_SGW_GTP_U,
    IFACE_S5_S8_PGW_GTP_U,
    IFACE_S5_S8_SGW_GTP_C,
    IFACE_S5_S8_SGW_GTP_U,
    IE_BEARER_CONTEXT,
    IE_EBI,
    IE_F_TEID,
    IE_IMSI,
    IE_PAA,
    MSG_CREATE_BEARER_REQUEST,
    MSG_CREATE_BEARER_RESPONSE,
    MSG_CREATE_SESSION_REQUEST,
    MSG_CREATE_SESSION_RESPONSE,
    MSG_DELETE_BEARER_REQUEST,
    MSG_DELETE_BEARER_RESPONSE,
    MSG_DELETE_SESSION_REQUEST,
    MSG_DELETE_SESSION_RESPONSE,
    MSG_DOWNLINK_DATA_NOTIFICATION,
    MSG_DOWNLINK_DATA_NOTIFICATION_ACK,
    MSG_MODIFY_BEARER_REQUEST,
    MSG_MODIFY_BEARER_RESPONSE,
    MSG_RELEASE_ACCESS_BEARERS_REQUEST,
    MSG_RELEASE_ACCESS_BEARERS_RESPONSE,
    build_create_bearer_request,
    build_create_bearer_response,
    build_delete_bearer_request,
    build_delete_bearer_response,
    build_gtpv2_msg,
    decode_f_teid_ie,
    decode_imsi_ie,
    decode_paa_ie,
    make_apn_ie,
    make_bearer_context_ie,
    make_bearer_qos_ie,
    make_cause_ie,
    make_ebi_ie,
    make_f_teid_ie,
    make_imsi_ie,
    make_paa_ie,
    make_rat_type_ie,
    make_serving_network_ie,
    parse_gtpv2_msg,
)

logger = logging.getLogger(__name__)


class _SgwUdpProtocol(asyncio.DatagramProtocol):
    def __init__(self, node: "SgwNode", iface: str) -> None:
        self.node = node
        self.iface = iface

    def datagram_received(self, data: bytes, addr: Tuple[str, int]) -> None:
        self.node.on_udp_datagram(self.iface, data, addr)


class SgwNode:
    """4G Serving Gateway (SGW)."""

    DEFAULT_IP = "127.0.0.22"

    def __init__(
        self,
        ip: str = DEFAULT_IP,
        s11_port: int = 2123,
        s1u_port: int = 2152,
        sgi_port: int = 0,
        enb_s1u_port: int = 2152,
        sgw_id: int = 1,
        pgw_ip: Optional[str] = None,
        pgw_s5c_port: int = 2123,
        pgw_s5u_port: int = 2152,
        trace_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
        local_clock: Optional[Any] = None,
    ) -> None:
        self.ip = ip
        self.s11_port = s11_port
        self.s1u_port = s1u_port
        self.sgi_port = sgi_port
        self.enb_s1u_port = enb_s1u_port
        self.sgw_id = sgw_id
        self.pgw_ip = pgw_ip
        self.pgw_s5c_port = pgw_s5c_port
        self.pgw_s5u_port = pgw_s5u_port
        self.trace_callback = trace_callback
        self.local_clock = local_clock

        self._s11_transport: Optional[asyncio.DatagramTransport] = None
        self._s1u_transport: Optional[asyncio.DatagramTransport] = None
        self._sgi_transport: Optional[asyncio.DatagramTransport] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self.is_running: bool = False

        self._next_s11_teid = 1001
        self._next_s1u_teid = 5001
        self._next_ue_ip_idx = 2
        self._seq = 1

        # Sessions mapped by SGW S11 TEID
        self.sessions: Dict[int, Dict[str, Any]] = {}
        # Mapping by MME S11 TEID
        self.mme_teid_to_sgw_teid: Dict[int, int] = {}
        # Pending S5-C responses keyed by GTPv2 seq
        self._pending_s5c: Dict[int, asyncio.Future[bytes]] = {}
        self._bg_tasks: set[asyncio.Task] = set()

    def _emit_s11_trace(self, name: str, raw: bytes, dst_addr: Tuple[str, int]) -> None:
        if not self.trace_callback:
            return
        ts = self.local_clock.now_ms() if self.local_clock else int(time.time() * 1000)
        self.trace_callback({
            "proto": "gtpv2",
            "src": f"sgw{self.sgw_id}",
            "dst": "mme",
            "raw_hex": raw.hex(),
            "ts_sim_ms": ts,
            "name": name,
            "l4": {"src": f"{self.ip}:2123", "dst": f"{dst_addr[0]}:2123"},
        })

    async def start(self) -> None:
        """Start listening on SGW interfaces."""
        if self.is_running:
            return

        loop = asyncio.get_running_loop()
        self._loop = loop

        # 1. S11 GTPv2-C Endpoint (also used for S5-C UDP towards PGW)
        t11, _ = await loop.create_datagram_endpoint(
            lambda: _SgwUdpProtocol(self, "S11"),
            local_addr=(self.ip, self.s11_port),
        )
        self._s11_transport = t11
        if self.s11_port == 0:
            self.s11_port = t11.get_extra_info("sockname")[1]

        # 2. S1-U GTPv1-U Endpoint
        t1u, _ = await loop.create_datagram_endpoint(
            lambda: _SgwUdpProtocol(self, "S1-U"),
            local_addr=(self.ip, self.s1u_port),
        )
        self._s1u_transport = t1u
        if self.s1u_port == 0:
            self.s1u_port = t1u.get_extra_info("sockname")[1]

        # 3. SGi Downlink IPv4 Endpoint (for DL user plane data & buffering/DDN)
        tsgi, _ = await loop.create_datagram_endpoint(
            lambda: _SgwUdpProtocol(self, "SGi"),
            local_addr=(self.ip, self.sgi_port),
        )
        self._sgi_transport = tsgi
        if self.sgi_port == 0:
            self.sgi_port = tsgi.get_extra_info("sockname")[1]

        self.is_running = True
        logger.info(
            f"SGW#{self.sgw_id} started on {self.ip} (S11:{self.s11_port}, S1-U:{self.s1u_port}, SGi:{self.sgi_port})"
        )

    async def stop(self) -> None:
        """Gracefully stop SGW transports."""
        self.is_running = False

        for fut in list(self._pending_s5c.values()):
            if not fut.done():
                fut.cancel()
        self._pending_s5c.clear()

        for t in list(self._bg_tasks):
            if not t.done():
                t.cancel()
        if self._bg_tasks:
            await asyncio.gather(*self._bg_tasks, return_exceptions=True)
            self._bg_tasks.clear()

        if self._s11_transport:
            self._s11_transport.close()
            self._s11_transport = None

        if self._s1u_transport:
            self._s1u_transport.close()
            self._s1u_transport = None

        if self._sgi_transport:
            self._sgi_transport.close()
            self._sgi_transport = None
        await asyncio.sleep(0.05)

        logger.info(f"SGW#{self.sgw_id} stopped")

    def _forward_dl_to_enb(self, sess: Dict[str, Any], ipv4_pkt: bytes) -> None:
        """Encapsulate IPv4 packet in GTPv1-U and send to eNB over real UDP S1-U."""
        enb_ip = sess.get("enb_s1u_ip")
        enb_teid = sess.get("enb_s1u_teid")
        if not enb_ip or not enb_teid or not self._s1u_transport:
            return
        gtp_pkt = encode_gtpu(teid=enb_teid, payload=ipv4_pkt, qfi=None, is_dl=True)
        if self.trace_callback:
            ts = self.local_clock.now_ms() if self.local_clock else int(time.time() * 1000)
            self.trace_callback({
                "proto": "gtp",
                "src": f"sgw{self.sgw_id}",
                "dst": "enb1",
                "raw_hex": gtp_pkt.hex(),
                "ts_sim_ms": ts,
                "name": "GTP-U G-PDU (DL)",
                "udp_sport": self.s1u_port,
                "udp_dport": sess.get("enb_s1u_port", self.enb_s1u_port),
                "l4": {"src": f"{self.ip}:{self.s1u_port}", "dst": f"{enb_ip}:{sess.get('enb_s1u_port', self.enb_s1u_port)}"},
            })
        dst_enb_port = sess.get("enb_s1u_port", self.enb_s1u_port)
        self._s1u_transport.sendto(gtp_pkt, (enb_ip, dst_enb_port))

    def _handle_sgi_downlink(self, data: bytes, addr: Tuple[str, int]) -> None:
        """Handle incoming IPv4 DL packet on SGi: buffer+DDN if IDLE, else forward via S1-U."""
        if len(data) < 20:
            return
        dst_ip = socket.inet_ntoa(data[16:20])
        target_sess = None
        for sess in self.sessions.values():
            if sess.get("ue_ip") == dst_ip:
                target_sess = sess
                break
        if not target_sess:
            logger.warning(f"SGW: SGi DL packet for unknown UE IP {dst_ip}")
            return

        if target_sess.get("state") == "IDLE" or not target_sess.get("enb_s1u_teid"):
            buf = target_sess.setdefault("dl_buffer", [])
            buf.append(data)
            logger.info(f"SGW: Buffered DL packet ({len(data)} bytes) for IDLE UE {dst_ip} (buf_len={len(buf)})")
            self.trigger_downlink_data_notification(target_sess["imsi"], ebi=target_sess.get("ebi", 5))
        else:
            self._forward_dl_to_enb(target_sess, data)

    def _handle_s1u_datagram(self, data: bytes, addr: Tuple[str, int]) -> None:
        try:
            gtp = decode_gtpu(data)
        except Exception:
            return
        teid = gtp["teid"]
        payload = gtp["payload"]
        for sess in self.sessions.values():
            if sess.get("sgw_s1u_teid") == teid:
                sess["enb_s1u_port"] = addr[1]
                if sess.get("pgw_ip") and sess.get("pgw_s5u_teid") and self._s1u_transport:
                    s5_gtp = encode_gtpu(teid=sess["pgw_s5u_teid"], payload=payload, qfi=None, is_dl=False)
                    if self.trace_callback:
                        ts = self.local_clock.now_ms() if self.local_clock else int(time.time() * 1000)
                        self.trace_callback({
                            "proto": "gtp",
                            "src": f"sgw{self.sgw_id}",
                            "dst": "pgw1",
                            "raw_hex": s5_gtp.hex(),
                            "ts_sim_ms": ts,
                            "name": "GTP-U G-PDU (UL S5-U)",
                            "udp_sport": self.s1u_port,
                            "udp_dport": self.pgw_s5u_port,
                            "l4": {"src": f"{self.ip}:{self.s1u_port}", "dst": f"{sess['pgw_ip']}:{self.pgw_s5u_port}"},
                        })
                    self._s1u_transport.sendto(s5_gtp, (sess["pgw_ip"], self.pgw_s5u_port))
                return
            if sess.get("sgw_s5u_teid") == teid:
                self._forward_dl_to_enb(sess, payload)
                return

    def on_udp_datagram(self, iface: str, data: bytes, addr: Tuple[str, int]) -> None:
        """Process incoming UDP datagram on S11, S1-U, or SGi."""
        if iface == "SGi":
            self._handle_sgi_downlink(data, addr)
            return
        if iface == "S1-U":
            self._handle_s1u_datagram(data, addr)
            return
        if iface == "S11":
            try:
                msg = parse_gtpv2_msg(data)
            except Exception as e:
                logger.error(f"SGW: Failed to parse GTPv2 message: {e}")
                return

            # Check if this is an S5-C response from PGW
            if msg["msg_type"] in (MSG_CREATE_SESSION_RESPONSE, MSG_DELETE_SESSION_RESPONSE):
                fut = self._pending_s5c.pop(msg["seq"], None)
                if fut and not fut.done():
                    fut.set_result(data)
                return

            # If PGW is configured over real S5-C UDP, coordinate Create Session asynchronously
            if msg["msg_type"] == MSG_CREATE_SESSION_REQUEST and self.pgw_ip and self._loop:
                task = self._loop.create_task(self._handle_create_session_with_pgw(msg, addr))
                self._bg_tasks.add(task)
                task.add_done_callback(self._bg_tasks.discard)
                return

            if msg["msg_type"] == MSG_CREATE_BEARER_REQUEST and self.pgw_ip:
                self._handle_create_bearer_from_pgw(msg, addr)
                return

            if msg["msg_type"] == MSG_DELETE_BEARER_REQUEST and self.pgw_ip:
                self._handle_delete_bearer_from_pgw(msg, addr)
                return

            self.handle_s11_message(data, addr)

    async def _send_s5c_request(self, req: bytes, seq: int) -> bytes:
        assert self._loop is not None and self._s11_transport is not None and self.pgw_ip is not None
        fut: asyncio.Future[bytes] = self._loop.create_future()
        self._pending_s5c[seq] = fut
        if self.trace_callback:
            ts = self.local_clock.now_ms() if self.local_clock else int(time.time() * 1000)
            self.trace_callback({
                "proto": "gtpv2",
                "src": f"sgw{self.sgw_id}",
                "dst": "pgw",
                "raw_hex": req.hex(),
                "ts_sim_ms": ts,
                "name": "CreateSessionRequest_S5",
                "l4": {"src": f"{self.ip}:2123", "dst": f"{self.pgw_ip}:2123"},
            })
        self._s11_transport.sendto(req, (self.pgw_ip, self.pgw_s5c_port))
        try:
            return await asyncio.wait_for(fut, timeout=3.0)
        finally:
            self._pending_s5c.pop(seq, None)

    async def _handle_create_session_with_pgw(self, msg: Dict[str, Any], addr: Tuple[str, int]) -> None:
        """Coordinate S5-C Create Session with real PGW over UDP, then reply S11 Create Session Response."""
        seq = msg["seq"]
        imsi = "unknown"
        mme_s11_teid = 0
        mme_s11_ip = addr[0]
        ebi = 5
        apn = "internet"

        for ie in msg["ies"]:
            t = ie["type"]
            v = ie["val"]
            if t == IE_IMSI:
                imsi = decode_imsi_ie(v)
            elif t == IE_F_TEID:
                teid_info = decode_f_teid_ie(v)
                mme_s11_teid = teid_info.get("teid", 0)
                if teid_info.get("ipv4"):
                    mme_s11_ip = teid_info["ipv4"]
            elif t == IE_BEARER_CONTEXT and len(v) >= 5 and v[0] == IE_EBI:
                ebi = v[4] & 0x0F

        sgw_s11_teid = self._next_s11_teid
        self._next_s11_teid += 1
        sgw_s1u_teid = self._next_s1u_teid
        self._next_s1u_teid += 1
        sgw_s5u_teid = self._next_s1u_teid
        self._next_s1u_teid += 1

        # Send S5-C Create Session Request to PGW over UDP
        s5_seq = self._seq
        self._seq += 1
        s5_b_ctx = make_bearer_context_ie(
            make_ebi_ie(ebi)
            + make_bearer_qos_ie(9)
            + make_f_teid_ie(IFACE_S5_S8_SGW_GTP_U, sgw_s5u_teid, self.ip)
        )
        s5_req = build_gtpv2_msg(
            msg_type=MSG_CREATE_SESSION_REQUEST,
            teid=0,
            seq=s5_seq,
            ies=[
                make_imsi_ie(imsi),
                make_serving_network_ie("001", "01"),
                make_rat_type_ie(6),
                make_f_teid_ie(IFACE_S5_S8_SGW_GTP_C, sgw_s11_teid, self.ip),
                make_apn_ie(apn),
                s5_b_ctx,
            ],
        )

        ue_ip = f"10.45.0.{self._next_ue_ip_idx}"
        self._next_ue_ip_idx += 1
        pgw_s5c_teid = 0
        pgw_s5u_teid = 0
        try:
            s5_resp_raw = await self._send_s5c_request(s5_req, s5_seq)
            s5_resp = parse_gtpv2_msg(s5_resp_raw)
            for ie in s5_resp["ies"]:
                if ie["type"] == IE_PAA:
                    parsed_ip = decode_paa_ie(ie["val"])
                    if parsed_ip:
                        ue_ip = parsed_ip
                elif ie["type"] == IE_F_TEID:
                    pgw_s5c_teid = decode_f_teid_ie(ie["val"]).get("teid", 0)
                elif ie["type"] == IE_BEARER_CONTEXT:
                    b_val = ie["val"]
                    bidx = 0
                    while bidx + 4 <= len(b_val):
                        bt = b_val[bidx]
                        bl = struct.unpack(">H", b_val[bidx + 1 : bidx + 3])[0]
                        bv = b_val[bidx + 4 : bidx + 4 + bl]
                        if bt == IE_F_TEID:
                            pgw_s5u_teid = decode_f_teid_ie(bv).get("teid", 0)
                        bidx += 4 + bl
        except Exception as e:
            logger.warning(f"SGW: S5-C PGW Create Session failed: {e}")
            return

        sess = {
            "imsi": imsi,
            "ebi": ebi,
            "sgw_s11_teid": sgw_s11_teid,
            "sgw_s1u_teid": sgw_s1u_teid,
            "sgw_s5u_teid": sgw_s5u_teid,
            "pgw_ip": self.pgw_ip,
            "pgw_s5c_teid": pgw_s5c_teid,
            "pgw_s5u_teid": pgw_s5u_teid,
            "mme_s11_teid": mme_s11_teid,
            "mme_s11_ip": mme_s11_ip,
            "mme_s11_port": addr[1],
            "ue_ip": ue_ip,
            "enb_s1u_ip": None,
            "enb_s1u_teid": None,
            "state": "ACTIVE",
        }
        self.sessions[sgw_s11_teid] = sess
        self.mme_teid_to_sgw_teid[mme_s11_teid] = sgw_s11_teid

        b_ctx_resp = make_bearer_context_ie(
            make_ebi_ie(ebi)
            + make_cause_ie(CAUSE_REQUEST_ACCEPTED)
            + make_f_teid_ie(IFACE_S1_U_SGW_GTP_U, sgw_s1u_teid, self.ip)
        )
        resp = build_gtpv2_msg(
            msg_type=MSG_CREATE_SESSION_RESPONSE,
            teid=mme_s11_teid,
            seq=seq,
            ies=[
                make_cause_ie(CAUSE_REQUEST_ACCEPTED),
                make_f_teid_ie(IFACE_S11_SGW_GTP_C, sgw_s11_teid, self.ip),
                make_paa_ie(ue_ip),
                b_ctx_resp,
            ],
        )
        self._emit_s11_trace("CreateSessionResponse", resp, addr)
        if self._s11_transport:
            self._s11_transport.sendto(resp, addr)

    def _handle_create_bearer_from_pgw(self, msg: Dict[str, Any], addr: Tuple[str, int]) -> None:
        sess = next(iter(self.sessions.values()), None)
        if not sess:
            return
        mme_s11_teid = sess.get("mme_s11_teid", 10)
        mme_ip = sess.get("mme_s11_ip", "127.0.0.21")
        mme_port = sess.get("mme_s11_port", 2123)
        cb_req = build_create_bearer_request(
            mme_s11_teid=mme_s11_teid,
            seq=msg["seq"],
            ebi=6,
            qci=1,
            sgw_s1u_teid=1002,
            charging_id=9876,
            linked_ebi=sess.get("ebi", 5),
        )
        self._emit_s11_trace("CreateBearerRequest", cb_req, (mme_ip, mme_port))
        if self._s11_transport:
            self._s11_transport.sendto(cb_req, (mme_ip, mme_port))

    def _handle_delete_bearer_from_pgw(self, msg: Dict[str, Any], addr: Tuple[str, int]) -> None:
        sess = next(iter(self.sessions.values()), None)
        if not sess:
            return
        mme_s11_teid = sess.get("mme_s11_teid", 10)
        mme_ip = sess.get("mme_s11_ip", "127.0.0.21")
        mme_port = sess.get("mme_s11_port", 2123)
        db_req = build_delete_bearer_request(
            mme_s11_teid=mme_s11_teid,
            seq=msg["seq"],
            ebi=6,
        )
        self._emit_s11_trace("DeleteBearerRequest", db_req, (mme_ip, mme_port))
        if self._s11_transport:
            self._s11_transport.sendto(db_req, (mme_ip, mme_port))

    def handle_s11_message(self, data: bytes, addr: Tuple[str, int]) -> Optional[bytes]:
        """Parse GTPv2-C message on S11 and reply."""
        try:
            msg = parse_gtpv2_msg(data)
        except Exception as e:
            logger.error(f"SGW: Failed to parse GTPv2 message: {e}")
            return None

        msg_type = msg["msg_type"]
        seq = msg["seq"]
        rx_teid = msg["teid"]

        # 1. Create Session Request
        if msg_type == MSG_CREATE_SESSION_REQUEST:
            imsi = "unknown"
            mme_s11_teid = 0
            mme_s11_ip = addr[0]
            ebi = 5

            for ie in msg["ies"]:
                t = ie["type"]
                v = ie["val"]
                if t == IE_IMSI:
                    imsi = decode_imsi_ie(v)
                elif t == IE_F_TEID:
                    teid_info = decode_f_teid_ie(v)
                    mme_s11_teid = teid_info.get("teid", 0)
                    if teid_info.get("ipv4"):
                        mme_s11_ip = teid_info["ipv4"]
                elif t == IE_BEARER_CONTEXT:
                    if len(v) >= 5 and v[0] == IE_EBI:
                        ebi = v[4] & 0x0F

            sgw_s11_teid = self._next_s11_teid
            self._next_s11_teid += 1

            sgw_s1u_teid = self._next_s1u_teid
            self._next_s1u_teid += 1

            ue_ip = f"10.45.0.{self._next_ue_ip_idx}"
            self._next_ue_ip_idx += 1

            sess = {
                "imsi": imsi,
                "ebi": ebi,
                "sgw_s11_teid": sgw_s11_teid,
                "sgw_s1u_teid": sgw_s1u_teid,
                "mme_s11_teid": mme_s11_teid,
                "mme_s11_ip": mme_s11_ip,
                "mme_s11_port": addr[1],
                "ue_ip": ue_ip,
                "enb_s1u_ip": None,
                "enb_s1u_teid": None,
                "state": "ACTIVE",
            }
            self.sessions[sgw_s11_teid] = sess
            self.mme_teid_to_sgw_teid[mme_s11_teid] = sgw_s11_teid

            b_ctx_resp = make_bearer_context_ie(
                make_ebi_ie(ebi)
                + make_cause_ie(CAUSE_REQUEST_ACCEPTED)
                + make_f_teid_ie(IFACE_S1_U_SGW_GTP_U, sgw_s1u_teid, self.ip)
            )

            resp = build_gtpv2_msg(
                msg_type=MSG_CREATE_SESSION_RESPONSE,
                teid=mme_s11_teid,
                seq=seq,
                ies=[
                    make_cause_ie(CAUSE_REQUEST_ACCEPTED),
                    make_f_teid_ie(IFACE_S11_SGW_GTP_C, sgw_s11_teid, self.ip),
                    make_paa_ie(ue_ip),
                    b_ctx_resp,
                ],
            )
            if self._s11_transport:
                self._emit_s11_trace("CreateSessionResponse", resp, addr)
                self._s11_transport.sendto(resp, addr)
            return resp

        # 2. Modify Bearer Request
        elif msg_type == MSG_MODIFY_BEARER_REQUEST:
            sgw_teid = rx_teid
            sess = self.sessions.get(sgw_teid)
            if not sess:
                logger.warning(f"SGW: Modify Bearer for unknown SGW TEID {sgw_teid}")
                resp = build_gtpv2_msg(
                    msg_type=MSG_MODIFY_BEARER_RESPONSE,
                    teid=0,
                    seq=seq,
                    ies=[make_cause_ie(CAUSE_CONTEXT_NOT_FOUND)],
                )
                if self._s11_transport:
                    self._emit_s11_trace("ModifyBearerResponse", resp, addr)
                    self._s11_transport.sendto(resp, addr)
                return resp

            # Extract optional MME S11 F-TEID (for inter-MME TAU) and eNB S1-U F-TEID
            enb_ip = None
            enb_teid = None
            for ie in msg["ies"]:
                if ie["type"] == IE_F_TEID:
                    f_info = decode_f_teid_ie(ie["val"])
                    if f_info.get("interface_type") == IFACE_S11_MME_GTP_C:
                        new_mme_teid = f_info.get("teid")
                        if new_mme_teid is not None:
                            sess["mme_s11_teid"] = new_mme_teid
                            sess["mme_s11_ip"] = f_info.get("ipv4", addr[0])
                            sess["mme_s11_port"] = addr[1]
                            self.mme_teid_to_sgw_teid[new_mme_teid] = sgw_teid
                elif ie["type"] == IE_BEARER_CONTEXT:
                    b_val = ie["val"]
                    idx = 0
                    while idx + 4 <= len(b_val):
                        t = b_val[idx]
                        l = struct.unpack(">H", b_val[idx + 1 : idx + 3])[0]
                        v = b_val[idx + 4 : idx + 4 + l]
                        if t == IE_F_TEID:
                            f_info = decode_f_teid_ie(v)
                            enb_ip = f_info.get("ipv4")
                            enb_teid = f_info.get("teid")
                        idx += 4 + l

            if enb_ip and enb_teid:
                if (sess.get("enb_s1u_ip"), sess.get("enb_s1u_teid")) != (enb_ip, enb_teid):
                    sess.pop("enb_s1u_port", None)
                sess["enb_s1u_ip"] = enb_ip
                sess["enb_s1u_teid"] = enb_teid
                sess["state"] = "ACTIVE"
                logger.info(f"SGW: Bearer modified with eNB S1-U {enb_ip}:{enb_teid}")

            b_ctx = make_bearer_context_ie(
                make_ebi_ie(sess["ebi"]) + make_cause_ie(CAUSE_REQUEST_ACCEPTED)
            )
            resp = build_gtpv2_msg(
                msg_type=MSG_MODIFY_BEARER_RESPONSE,
                teid=sess["mme_s11_teid"],
                seq=seq,
                ies=[make_cause_ie(CAUSE_REQUEST_ACCEPTED), b_ctx],
            )
            if self._s11_transport:
                self._emit_s11_trace("ModifyBearerResponse", resp, addr)
                self._s11_transport.sendto(resp, addr)
            # Flush any buffered DL packets now that eNB S1-U tunnel is active
            if sess.get("enb_s1u_ip") and sess.get("enb_s1u_teid"):
                dl_buf = sess.get("dl_buffer", [])
                if dl_buf:
                    pending = list(dl_buf)
                    dl_buf.clear()
                    for pkt in pending:
                        self._forward_dl_to_enb(sess, pkt)
            return resp

        # 3. Release Access Bearers Request
        elif msg_type == MSG_RELEASE_ACCESS_BEARERS_REQUEST:
            sgw_teid = rx_teid
            sess = self.sessions.get(sgw_teid)
            if sess:
                sess["enb_s1u_ip"] = None
                sess["enb_s1u_teid"] = None
                sess["state"] = "IDLE"
                logger.info(f"SGW: Access bearers released for IMSI {sess['imsi']}")

            resp = build_gtpv2_msg(
                msg_type=MSG_RELEASE_ACCESS_BEARERS_RESPONSE,
                teid=sess["mme_s11_teid"] if sess else 0,
                seq=seq,
                ies=[make_cause_ie(CAUSE_REQUEST_ACCEPTED)],
            )
            if self._s11_transport:
                self._emit_s11_trace("ReleaseAccessBearersResponse", resp, addr)
                self._s11_transport.sendto(resp, addr)
            return resp

        # 4. Delete Session Request
        elif msg_type == MSG_DELETE_SESSION_REQUEST:
            sgw_teid = rx_teid
            sess = self.sessions.pop(sgw_teid, None)
            mme_teid = sess["mme_s11_teid"] if sess else 0
            if sess and sess["mme_s11_teid"] in self.mme_teid_to_sgw_teid:
                del self.mme_teid_to_sgw_teid[sess["mme_s11_teid"]]

            if sess and self.pgw_ip and sess.get("pgw_s5c_teid") and self._s11_transport:
                s5_del = build_gtpv2_msg(
                    msg_type=MSG_DELETE_SESSION_REQUEST,
                    teid=sess["pgw_s5c_teid"],
                    seq=self._seq,
                )
                self._seq += 1
                self._s11_transport.sendto(s5_del, (self.pgw_ip, self.pgw_s5c_port))

            resp = build_gtpv2_msg(
                msg_type=MSG_DELETE_SESSION_RESPONSE,
                teid=mme_teid,
                seq=seq,
                ies=[make_cause_ie(CAUSE_REQUEST_ACCEPTED)],
            )
            if self._s11_transport:
                self._emit_s11_trace("DeleteSessionResponse", resp, addr)
                self._s11_transport.sendto(resp, addr)
            return resp

        # 5. Downlink Data Notification Acknowledge
        elif msg_type == MSG_DOWNLINK_DATA_NOTIFICATION_ACK:
            logger.info(f"SGW: Downlink Data Notification Ack received from MME TEID {rx_teid}")
            return None

        # 6. Create Bearer Response from MME
        elif msg_type == MSG_CREATE_BEARER_RESPONSE:
            sess = next(iter(self.sessions.values()), None)
            if sess and self.pgw_ip and self._s11_transport:
                cb_res = build_create_bearer_response(
                    sgw_s11_teid=sess.get("pgw_s5c_teid", 0),
                    seq=seq,
                    ebi=6,
                )
                self._s11_transport.sendto(cb_res, (self.pgw_ip, self.pgw_s5c_port))
            return None

        # 7. Delete Bearer Response from MME
        elif msg_type == MSG_DELETE_BEARER_RESPONSE:
            sess = next(iter(self.sessions.values()), None)
            if sess and self.pgw_ip and self._s11_transport:
                db_res = build_delete_bearer_response(
                    sgw_s11_teid=sess.get("pgw_s5c_teid", 0),
                    seq=seq,
                    ebi=6,
                )
                self._s11_transport.sendto(db_res, (self.pgw_ip, self.pgw_s5c_port))
            return None

        return None

    def trigger_downlink_data_notification(self, imsi: str, ebi: int = 5) -> Optional[bytes]:
        """Trigger GTPv2-C Downlink Data Notification towards MME when DL data arrives for an IDLE UE."""
        target_sess = None
        for sess in self.sessions.values():
            if sess.get("imsi") == imsi:
                target_sess = sess
                break
        if not target_sess:
            logger.warning(f"SGW: No session found for IMSI {imsi} to send DDN")
            return None

        ddn = build_gtpv2_msg(
            msg_type=MSG_DOWNLINK_DATA_NOTIFICATION,
            teid=target_sess["mme_s11_teid"],
            seq=self._seq,
            ies=[make_ebi_ie(ebi)],
        )
        self._seq += 1
        if self._s11_transport and target_sess.get("mme_s11_ip") and target_sess.get("mme_s11_port"):
            dst = (target_sess["mme_s11_ip"], target_sess["mme_s11_port"])
            self._emit_s11_trace("DownlinkDataNotification", ddn, dst)
            self._s11_transport.sendto(ddn, dst)
        return ddn
