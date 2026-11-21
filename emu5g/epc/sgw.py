"""4G LTE Serving Gateway (SGW) Network Function (TS 23.401 / TS 29.274 / TS 29.281).

Task T7.1 & T7.2b:
- Binds to IP loopback 127.0.0.22.
- Interfaces:
  - S11: UDP 2123 (GTPv2-C towards MME)
  - S1-U / S5-U: UDP 2152 (GTPv1-U user plane towards eNodeB / PGW)
- Handles GTPv2-C:
  - Create Session Request / Response (S11)
  - Modify Bearer Request / Response (S11)
  - Delete Session Request / Response (S11)
  - Release Access Bearers Request / Response (S11)
  - Downlink Data Notification (S11)
"""

from __future__ import annotations

import asyncio
import logging
import struct
from typing import Any, Callable, Dict, List, Optional, Tuple

from emu5g.epc.gtpv2 import (
    CAUSE_CONTEXT_NOT_FOUND,
    CAUSE_REQUEST_ACCEPTED,
    IFACE_S11_MME_GTP_C,
    IFACE_S11_SGW_GTP_C,
    IFACE_S1_U_ENB_GTP_U,
    IFACE_S1_U_SGW_GTP_U,
    IE_BEARER_CONTEXT,
    IE_EBI,
    IE_F_TEID,
    IE_IMSI,
    MSG_CREATE_SESSION_REQUEST,
    MSG_CREATE_SESSION_RESPONSE,
    MSG_DELETE_SESSION_REQUEST,
    MSG_DELETE_SESSION_RESPONSE,
    MSG_DOWNLINK_DATA_NOTIFICATION,
    MSG_DOWNLINK_DATA_NOTIFICATION_ACK,
    MSG_MODIFY_BEARER_REQUEST,
    MSG_MODIFY_BEARER_RESPONSE,
    MSG_RELEASE_ACCESS_BEARERS_REQUEST,
    MSG_RELEASE_ACCESS_BEARERS_RESPONSE,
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
        sgw_id: int = 1,
        trace_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
    ) -> None:
        self.ip = ip
        self.s11_port = s11_port
        self.s1u_port = s1u_port
        self.sgw_id = sgw_id
        self.trace_callback = trace_callback

        self._s11_transport: Optional[asyncio.DatagramTransport] = None
        self._s1u_transport: Optional[asyncio.DatagramTransport] = None
        self.is_running: bool = False

        self._next_s11_teid = 1001
        self._next_s1u_teid = 5001
        self._next_ue_ip_idx = 2
        self._seq = 1

        # Sessions mapped by SGW S11 TEID
        self.sessions: Dict[int, Dict[str, Any]] = {}
        # Mapping by MME S11 TEID
        self.mme_teid_to_sgw_teid: Dict[int, int] = {}

    async def start(self) -> None:
        """Start listening on SGW interfaces."""
        if self.is_running:
            return

        loop = asyncio.get_running_loop()

        # 1. S11 GTPv2-C Endpoint
        t11, _ = await loop.create_datagram_endpoint(
            lambda: _SgwUdpProtocol(self, "S11"),
            local_addr=(self.ip, self.s11_port),
        )
        self._s11_transport = t11

        # 2. S1-U GTPv1-U Endpoint
        t1u, _ = await loop.create_datagram_endpoint(
            lambda: _SgwUdpProtocol(self, "S1-U"),
            local_addr=(self.ip, self.s1u_port),
        )
        self._s1u_transport = t1u
        self.is_running = True
        logger.info(f"SGW#{self.sgw_id} started on {self.ip} (S11:{self.s11_port}, S1-U:{self.s1u_port})")

    async def stop(self) -> None:
        """Gracefully stop SGW transports."""
        self.is_running = False

        if self._s11_transport:
            self._s11_transport.close()
            self._s11_transport = None

        if self._s1u_transport:
            self._s1u_transport.close()
            self._s1u_transport = None
        await asyncio.sleep(0.05)

        logger.info(f"SGW#{self.sgw_id} stopped")

    def on_udp_datagram(self, iface: str, data: bytes, addr: Tuple[str, int]) -> None:
        """Process incoming UDP datagram on S11 or S1-U."""
        if iface == "S11":
            self.handle_s11_message(data, addr)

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
                    # Parse inner EBI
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
                    self._s11_transport.sendto(resp, addr)
                return resp

            # Extract eNB S1-U F-TEID
            enb_ip = None
            enb_teid = None
            for ie in msg["ies"]:
                if ie["type"] == IE_BEARER_CONTEXT:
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
                sess["enb_s1u_ip"] = enb_ip
                sess["enb_s1u_teid"] = enb_teid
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
                self._s11_transport.sendto(resp, addr)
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
                self._s11_transport.sendto(resp, addr)
            return resp

        # 4. Delete Session Request
        elif msg_type == MSG_DELETE_SESSION_REQUEST:
            sgw_teid = rx_teid
            sess = self.sessions.pop(sgw_teid, None)
            mme_teid = sess["mme_s11_teid"] if sess else 0
            if sess and sess["mme_s11_teid"] in self.mme_teid_to_sgw_teid:
                del self.mme_teid_to_sgw_teid[sess["mme_s11_teid"]]

            resp = build_gtpv2_msg(
                msg_type=MSG_DELETE_SESSION_RESPONSE,
                teid=mme_teid,
                seq=seq,
                ies=[make_cause_ie(CAUSE_REQUEST_ACCEPTED)],
            )
            if self._s11_transport:
                self._s11_transport.sendto(resp, addr)
            return resp

        # 5. Downlink Data Notification Acknowledge
        elif msg_type == MSG_DOWNLINK_DATA_NOTIFICATION_ACK:
            logger.info(f"SGW: Downlink Data Notification Ack received from MME TEID {rx_teid}")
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
            self._s11_transport.sendto(ddn, (target_sess["mme_s11_ip"], target_sess["mme_s11_port"]))
        return ddn
