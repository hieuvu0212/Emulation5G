"""4G LTE Mobility Management Entity (MME) Network Function (TS 23.401 / TS 36.413 / TS 24.301).

Task T7.1 & T7.2a:
- Binds to IP loopback 127.0.0.21.
- Interfaces:
  - S1-MME: TCP 36412 (S1AP server towards eNodeBs)
  - S11: UDP 2123 (GTPv2-C towards SGW)
  - S6a: TCP 3868 (Diameter S6a towards HSS)
- Implements EPS-AKA state machine: InitialUEMessage -> S6a AIR/AIA -> Auth Req/Resp -> SMC/Complete.
- Supports Identity Request/Response, Auth Failure (MAC/Synch), Auth Reject, and SMC Reject.
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

from emu5g.crypto.kdf import derive_k_asme, derive_k_nas_enc_eps, derive_k_nas_int_eps
from emu5g.epc.diameter import (
    DIAMETER_SUCCESS,
    build_s6a_air,
    decode_s6a_aia,
)
from emu5g.epc.hss import HssNode
from emu5g.epc.nas import (
    CAUSE_EPS_SERVICES_NOT_ALLOWED,
    CAUSE_MAC_FAILURE,
    CAUSE_SECURITY_MODE_REJECTED,
    CAUSE_SYNCH_FAILURE,
    MSG_ATTACH_REQUEST,
    MSG_AUTHENTICATION_FAILURE,
    MSG_AUTHENTICATION_RESPONSE,
    MSG_IDENTITY_RESPONSE,
    MSG_SECURITY_MODE_COMPLETE,
    MSG_SECURITY_MODE_REJECT,
    SEC_HDR_INTEGRITY_NEW_SECURITY_CONTEXT,
    build_auth_reject,
    build_auth_request,
    build_identity_request,
    build_security_mode_command,
    decode_attach_request,
    decode_auth_failure,
    decode_auth_response,
    decode_identity_response,
    decode_security_mode_command,
    unwrap_nas_security,
    wrap_nas_security,
)
from emu5g.epc.s1ap import (
    PROC_DOWNLINK_NAS_TRANSPORT,
    PROC_INITIAL_UE_MESSAGE,
    PROC_UPLINK_NAS_TRANSPORT,
    build_downlink_nas_transport,
    decode_s1ap_pdu,
)

logger = logging.getLogger(__name__)


class _MmeUdpProtocol(asyncio.DatagramProtocol):
    def __init__(self, node: "MmeNode") -> None:
        self.node = node

    def datagram_received(self, data: bytes, addr: Tuple[str, int]) -> None:
        self.node.on_udp_datagram(data, addr)


class MmeNode:
    """4G Mobility Management Entity (MME)."""

    DEFAULT_IP = "127.0.0.21"

    def __init__(
        self,
        ip: str = DEFAULT_IP,
        s1ap_port: int = 36412,
        s11_port: int = 2123,
        s6a_port: int = 3868,
        mme_id: int = 1,
        mme_group_id: int = 1,
        mme_code: int = 1,
        hss_node: Optional[HssNode] = None,
        hss_ip: Optional[str] = None,
        hss_s6a_port: int = 3868,
        trace_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
        local_clock: Optional[Any] = None,
    ) -> None:
        self.ip = ip
        self.s1ap_port = s1ap_port
        self.s11_port = s11_port
        self.s6a_port = s6a_port
        self.mme_id = mme_id
        self.mme_group_id = mme_group_id
        self.mme_code = mme_code
        self.hss_node = hss_node
        self.hss_ip = hss_ip
        self.hss_s6a_port = hss_s6a_port
        self.trace_callback = trace_callback
        self.local_clock = local_clock

        self._s1ap_server: Optional[asyncio.Server] = None
        self._s6a_server: Optional[asyncio.Server] = None
        self._s11_transport: Optional[asyncio.DatagramTransport] = None
        self.is_running: bool = False
        self.active_connections: List[asyncio.StreamWriter] = []

        # UE Contexts: mme_ue_s1ap_id -> context dict
        self._next_mme_ue_id = 1
        self.ue_contexts: Dict[int, Dict[str, Any]] = {}

    def allocate_ue_context(self, enb_ue_s1ap_id: int) -> int:
        """Allocate new MME UE S1AP ID and initialize UE Context."""
        mme_ue_id = self._next_mme_ue_id
        self._next_mme_ue_id += 1
        self.ue_contexts[mme_ue_id] = {
            "mme_ue_s1ap_id": mme_ue_id,
            "enb_ue_s1ap_id": enb_ue_s1ap_id,
            "state": "INITIAL",
            "imsi": None,
            "rand": None,
            "autn": None,
            "xres": None,
            "kasme": None,
            "k_nas_enc": None,
            "k_nas_int": None,
            "security_active": False,
            "ul_nas_count": 0,
            "dl_nas_count": 0,
            "selected_cipher_alg": 2,  # 128-EEA2
            "selected_integ_alg": 2,   # 128-EIA2
            "last_error": None,
        }
        return mme_ue_id

    def get_context_by_enb_ue_id(self, enb_ue_s1ap_id: int) -> Optional[Dict[str, Any]]:
        for ctx in self.ue_contexts.values():
            if ctx.get("enb_ue_s1ap_id") == enb_ue_s1ap_id:
                return ctx
        return None

    async def query_hss_s6a(self, air_bytes: bytes) -> bytes:
        """Query HSS over Diameter S6a (via TCP socket or direct reference)."""
        if self.hss_ip:
            reader, writer = await asyncio.open_connection(self.hss_ip, self.hss_s6a_port)
            try:
                writer.write(air_bytes)
                await writer.drain()
                hdr_bytes = await reader.read(4)
                if not hdr_bytes or len(hdr_bytes) < 4:
                    raise ConnectionError("Empty or short response from HSS")
                msg_len = int.from_bytes(hdr_bytes[1:4], "big")
                rest_len = msg_len - 4
                rest_bytes = await reader.readexactly(rest_len)
                full_aia = hdr_bytes + rest_bytes
                return full_aia
            finally:
                writer.close()
                try:
                    await asyncio.wait_for(writer.wait_closed(), timeout=0.2)
                except Exception:
                    pass
        elif self.hss_node:
            return self.hss_node.handle_diameter_message(air_bytes)
        else:
            raise RuntimeError("Neither HSS IP nor HSS Node configured on MME")

    async def process_initial_ue_message_async(
        self,
        enb_ue_s1ap_id: int,
        nas_pdu: bytes,
        plmn_id: bytes = b"\x00\xf1\x10",
    ) -> Tuple[int, bytes]:
        """Asynchronously process S1AP InitialUEMessage (Attach Request) over S6a."""
        mme_ue_id = self.allocate_ue_context(enb_ue_s1ap_id)
        ctx = self.ue_contexts[mme_ue_id]

        att_info = decode_attach_request(nas_pdu)
        imsi = att_info.get("imsi")
        ctx["imsi"] = imsi

        # S6a AIR -> AIA
        air_bytes = build_s6a_air(imsi=imsi, plmn_id=plmn_id, eeid=mme_ue_id)
        aia_bytes = await self.query_hss_s6a(air_bytes)
        aia_info = decode_s6a_aia(aia_bytes)

        if aia_info.get("result_code") != DIAMETER_SUCCESS:
            logger.error(f"HSS rejected authentication for IMSI {imsi}")
            ctx["state"] = "AUTH_REJECTED"
            rej_nas = build_auth_reject()
            s1ap_resp = build_downlink_nas_transport(
                mme_ue_s1ap_id=mme_ue_id,
                enb_ue_s1ap_id=enb_ue_s1ap_id,
                nas_pdu=rej_nas,
            )
            return mme_ue_id, s1ap_resp

        # Store vector & derive NAS keys
        ctx["rand"] = aia_info["rand"]
        ctx["autn"] = aia_info["autn"]
        ctx["xres"] = aia_info["xres"]
        ctx["kasme"] = aia_info["kasme"]

        ctx["k_nas_enc"] = derive_k_nas_enc_eps(ctx["kasme"], ctx["selected_cipher_alg"])
        ctx["k_nas_int"] = derive_k_nas_int_eps(ctx["kasme"], ctx["selected_integ_alg"])
        ctx["state"] = "AUTH_REQUEST_SENT"

        # Build EMM Authentication Request
        auth_req_nas = build_auth_request(
            rand=ctx["rand"],
            autn=ctx["autn"],
            eksi=1,
        )
        s1ap_resp = build_downlink_nas_transport(
            mme_ue_s1ap_id=mme_ue_id,
            enb_ue_s1ap_id=enb_ue_s1ap_id,
            nas_pdu=auth_req_nas,
        )
        return mme_ue_id, s1ap_resp

    def process_initial_ue_message(
        self,
        enb_ue_s1ap_id: int,
        nas_pdu: bytes,
        plmn_id: bytes = b"\x00\xf1\x10",
        hss_node: Optional[HssNode] = None,
    ) -> Tuple[int, bytes]:
        """Process S1AP InitialUEMessage (Attach Request) and return S1AP DownlinkNASTransport.

        Flow:
            1. Allocate MME-UE-S1AP-ID.
            2. Decode EMM Attach Request.
            3. Obtain EPS-AKA vector from HSS via S6a AIR/AIA.
            4. Derive K_NASenc and K_NASint from K_ASME.
            5. Return S1AP DownlinkNASTransport carrying EMM Authentication Request.
        """
        hss = hss_node or self.hss_node
        if hss is None:
            raise RuntimeError("HSS node not configured on MME")

        mme_ue_id = self.allocate_ue_context(enb_ue_s1ap_id)
        ctx = self.ue_contexts[mme_ue_id]

        att_info = decode_attach_request(nas_pdu)
        imsi = att_info.get("imsi")
        ctx["imsi"] = imsi

        # S6a AIR -> AIA
        air_bytes = build_s6a_air(imsi=imsi, plmn_id=plmn_id, eeid=mme_ue_id)
        aia_bytes = hss.handle_diameter_message(air_bytes)
        aia_info = decode_s6a_aia(aia_bytes)

        if aia_info.get("result_code") != DIAMETER_SUCCESS:
            logger.error(f"HSS rejected authentication for IMSI {imsi}")
            ctx["state"] = "AUTH_REJECTED"
            rej_nas = build_auth_reject()
            s1ap_resp = build_downlink_nas_transport(
                mme_ue_s1ap_id=mme_ue_id,
                enb_ue_s1ap_id=enb_ue_s1ap_id,
                nas_pdu=rej_nas,
            )
            return mme_ue_id, s1ap_resp

        # Store vector & derive NAS keys
        ctx["rand"] = aia_info["rand"]
        ctx["autn"] = aia_info["autn"]
        ctx["xres"] = aia_info["xres"]
        ctx["kasme"] = aia_info["kasme"]

        ctx["k_nas_enc"] = derive_k_nas_enc_eps(ctx["kasme"], ctx["selected_cipher_alg"])
        ctx["k_nas_int"] = derive_k_nas_int_eps(ctx["kasme"], ctx["selected_integ_alg"])
        ctx["state"] = "AUTH_REQUEST_SENT"

        # Build EMM Authentication Request
        auth_req_nas = build_auth_request(
            rand=ctx["rand"],
            autn=ctx["autn"],
            eksi=1,
        )
        s1ap_resp = build_downlink_nas_transport(
            mme_ue_s1ap_id=mme_ue_id,
            enb_ue_s1ap_id=enb_ue_s1ap_id,
            nas_pdu=auth_req_nas,
        )
        return mme_ue_id, s1ap_resp

    def process_uplink_nas_transport(
        self,
        mme_ue_s1ap_id: int,
        enb_ue_s1ap_id: int,
        nas_pdu: bytes,
    ) -> Optional[bytes]:
        """Process S1AP UplinkNASTransport message and return downlink S1AP response (if any)."""
        if mme_ue_s1ap_id not in self.ue_contexts:
            logger.error(f"Unknown MME-UE-S1AP-ID {mme_ue_s1ap_id}")
            return None

        ctx = self.ue_contexts[mme_ue_s1ap_id]
        if not nas_pdu:
            return None

        # Check message type from first byte(s)
        sec_hdr = (nas_pdu[0] >> 4) & 0x0F
        plain_nas = nas_pdu

        if sec_hdr != 0:
            # Protected NAS message
            is_valid, plain_nas, _ = unwrap_nas_security(
                protected_nas=nas_pdu,
                k_nas_int=ctx["k_nas_int"],
                k_nas_enc=ctx["k_nas_enc"],
                count=ctx["ul_nas_count"],
                bearer=0,
                direction=0,
                cipher_alg=ctx["selected_cipher_alg"] if ctx["security_active"] else 0,
            )
            if not is_valid:
                logger.error(f"NAS integrity verification failed for UE {mme_ue_id}")
                ctx["last_error"] = "MAC_VERIFICATION_FAILED"
                return None
            ctx["ul_nas_count"] += 1

        msg_type = plain_nas[1] if len(plain_nas) > 1 else plain_nas[0]

        # 1. EMM Authentication Response
        if msg_type == MSG_AUTHENTICATION_RESPONSE:
            resp_info = decode_auth_response(plain_nas)
            ue_res = resp_info.get("res")
            if ue_res == ctx["xres"]:
                logger.info(f"EPS-AKA success for IMSI {ctx['imsi']}")
                ctx["state"] = "AUTH_SUCCESS"
                # Send Security Mode Command
                smc_plain = build_security_mode_command(
                    cipher_alg=ctx["selected_cipher_alg"],
                    integ_alg=ctx["selected_integ_alg"],
                    eksi=1,
                    ue_sec_cap=b"\xf0\x70",
                )
                # SMC is sent integrity protected with new EPS security context (Type 3)
                smc_wire = wrap_nas_security(
                    plain_nas=smc_plain,
                    k_nas_int=ctx["k_nas_int"],
                    count=ctx["dl_nas_count"],
                    bearer=0,
                    direction=1,
                    sec_hdr_type=SEC_HDR_INTEGRITY_NEW_SECURITY_CONTEXT,
                )
                ctx["dl_nas_count"] += 1
                ctx["state"] = "SMC_SENT"
                return build_downlink_nas_transport(
                    mme_ue_s1ap_id=mme_ue_s1ap_id,
                    enb_ue_s1ap_id=enb_ue_s1ap_id,
                    nas_pdu=smc_wire,
                )
            else:
                logger.warning(f"EPS-AKA RES mismatch for IMSI {ctx['imsi']}")
                ctx["state"] = "AUTH_REJECTED"
                ctx["last_error"] = "RES_MISMATCH"
                rej_nas = build_auth_reject()
                return build_downlink_nas_transport(
                    mme_ue_s1ap_id=mme_ue_s1ap_id,
                    enb_ue_s1ap_id=enb_ue_s1ap_id,
                    nas_pdu=rej_nas,
                )

        # 2. EMM Authentication Failure
        elif msg_type == MSG_AUTHENTICATION_FAILURE:
            fail_info = decode_auth_failure(plain_nas)
            cause = fail_info.get("cause")
            ctx["state"] = "AUTH_FAILED"
            ctx["last_error"] = f"AUTH_FAILURE_CAUSE_{cause}"
            logger.warning(f"UE reported Auth Failure: cause={cause}")
            return None

        # 3. EMM Security Mode Complete
        elif msg_type == MSG_SECURITY_MODE_COMPLETE:
            logger.info(f"Security Mode Complete received for IMSI {ctx['imsi']}")
            ctx["security_active"] = True
            ctx["state"] = "SECURITY_ACTIVE"
            return None

        # 4. EMM Security Mode Reject
        elif msg_type == MSG_SECURITY_MODE_REJECT:
            rej_cause = plain_nas[2] if len(plain_nas) > 2 else CAUSE_SECURITY_MODE_REJECTED
            logger.warning(f"UE rejected Security Mode Command: cause={rej_cause}")
            ctx["state"] = "SMC_REJECTED"
            ctx["last_error"] = f"SMC_REJECT_CAUSE_{rej_cause}"
            return None

        # 5. EMM Identity Response
        elif msg_type == MSG_IDENTITY_RESPONSE:
            id_info = decode_identity_response(plain_nas)
            ctx["imsi"] = id_info.get("imsi")
            logger.info(f"Identity Response received IMSI {ctx['imsi']}")
            return None

        return None

    def trigger_identity_request(self, mme_ue_s1ap_id: int) -> bytes:
        """Trigger Identity Request towards UE."""
        ctx = self.ue_contexts[mme_ue_s1ap_id]
        enb_ue_id = ctx["enb_ue_s1ap_id"]
        id_req = build_identity_request(id_type=1)
        return build_downlink_nas_transport(
            mme_ue_s1ap_id=mme_ue_s1ap_id,
            enb_ue_s1ap_id=enb_ue_id,
            nas_pdu=id_req,
        )

    def on_udp_datagram(self, data: bytes, addr: Tuple[str, int]) -> None:
        pass

    async def start(self) -> None:
        """Start listening on MME interfaces."""
        if self.is_running:
            return

        loop = asyncio.get_running_loop()

        self._s1ap_server = await asyncio.start_server(
            self._handle_s1ap_conn, host=self.ip, port=self.s1ap_port
        )
        if self.s1ap_port == 0 and self._s1ap_server.sockets:
            self.s1ap_port = self._s1ap_server.sockets[0].getsockname()[1]
        self._s6a_server = await asyncio.start_server(
            self._handle_s6a_conn, host=self.ip, port=self.s6a_port
        )
        if self.s6a_port == 0 and self._s6a_server.sockets:
            self.s6a_port = self._s6a_server.sockets[0].getsockname()[1]
        t, _ = await loop.create_datagram_endpoint(
            lambda: _MmeUdpProtocol(self),
            local_addr=(self.ip, self.s11_port),
        )
        self._s11_transport = t
        self.is_running = True
        logger.info(f"MME#{self.mme_id} started on {self.ip}")

    async def stop(self) -> None:
        """Gracefully stop MME servers."""
        self.is_running = False

        for w in list(self.active_connections):
            try:
                w.close()
                await asyncio.wait_for(w.wait_closed(), timeout=0.2)
            except asyncio.TimeoutError:
                logger.warning(f"MME#{self.mme_id}: active connection wait_closed timed out")
            except Exception as e:
                logger.warning(f"MME#{self.mme_id}: active connection close error: {e}")
        self.active_connections.clear()

        if self._s1ap_server:
            self._s1ap_server.close()
            try:
                await asyncio.wait_for(self._s1ap_server.wait_closed(), timeout=0.5)
            except asyncio.TimeoutError:
                logger.warning(f"MME#{self.mme_id}: s1ap server wait_closed timed out")
            except Exception as e:
                logger.warning(f"MME#{self.mme_id}: s1ap server wait_closed error: {e}")
            self._s1ap_server = None

        if self._s6a_server:
            self._s6a_server.close()
            try:
                await asyncio.wait_for(self._s6a_server.wait_closed(), timeout=0.5)
            except asyncio.TimeoutError:
                logger.warning(f"MME#{self.mme_id}: s6a server wait_closed timed out")
            except Exception as e:
                logger.warning(f"MME#{self.mme_id}: s6a server wait_closed error: {e}")
            self._s6a_server = None

        if self._s11_transport:
            self._s11_transport.close()
            self._s11_transport = None

        logger.info(f"MME#{self.mme_id} stopped")

    async def _handle_s1ap_conn(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.active_connections.append(writer)
        try:
            while self.is_running:
                data = await reader.read(4096)
                if not data:
                    break
                pdu_info = decode_s1ap_pdu(data)
                proc_code = pdu_info.get("procedure_code")
                enb_ue_id = pdu_info.get("enb_ue_s1ap_id", 1)
                mme_ue_id = pdu_info.get("mme_ue_s1ap_id")

                if self.trace_callback:
                    ts = self.local_clock.now_ms() if self.local_clock else int(time.time() * 1000)
                    self.trace_callback({
                        "proto": "s1ap",
                        "src": f"enb{enb_ue_id}",
                        "dst": f"mme{self.mme_id}",
                        "raw_hex": data.hex(),
                        "ts_sim_ms": ts,
                        "name": pdu_info.get("message_name", "S1AP"),
                    })

                if proc_code == PROC_INITIAL_UE_MESSAGE:
                    nas_pdu = pdu_info.get("nas_pdu", b"")
                    mme_ue_id, resp = await self.process_initial_ue_message_async(enb_ue_id, nas_pdu)
                    if self.trace_callback:
                        ts = self.local_clock.now_ms() if self.local_clock else int(time.time() * 1000)
                        self.trace_callback({
                            "proto": "s1ap",
                            "src": f"mme{self.mme_id}",
                            "dst": f"enb{enb_ue_id}",
                            "raw_hex": resp.hex(),
                            "ts_sim_ms": ts,
                            "name": "DownlinkNASTransport",
                        })
                    writer.write(resp)
                    await writer.drain()
                elif proc_code == PROC_UPLINK_NAS_TRANSPORT:
                    nas_pdu = pdu_info.get("nas_pdu", b"")
                    resp = self.process_uplink_nas_transport(mme_ue_id, enb_ue_id, nas_pdu)
                    if resp:
                        if self.trace_callback:
                            ts = self.local_clock.now_ms() if self.local_clock else int(time.time() * 1000)
                            self.trace_callback({
                                "proto": "s1ap",
                                "src": f"mme{self.mme_id}",
                                "dst": f"enb{enb_ue_id}",
                                "raw_hex": resp.hex(),
                                "ts_sim_ms": ts,
                                "name": "DownlinkNASTransport",
                            })
                        writer.write(resp)
                        await writer.drain()
        except Exception as e:
            logger.debug(f"MME S1AP conn error: {e}")
        finally:
            try:
                writer.close()
                await asyncio.wait_for(writer.wait_closed(), timeout=0.2)
            except Exception:
                pass
            if writer in self.active_connections:
                self.active_connections.remove(writer)

    async def _handle_s6a_conn(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.active_connections.append(writer)
        try:
            while self.is_running:
                data = await reader.read(4096)
                if not data:
                    break
        except Exception:
            pass
        finally:
            try:
                writer.close()
                await asyncio.wait_for(writer.wait_closed(), timeout=0.2)
            except Exception:
                pass
            if writer in self.active_connections:
                self.active_connections.remove(writer)
