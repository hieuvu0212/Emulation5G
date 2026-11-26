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
import json
import socket

import logging

import struct

import time

from typing import Any, Callable, Dict, List, Optional, Tuple



from emu5g.common.framing import async_read_frame, send_frame
from emu5g.crypto.nia2 import compute_nia2
from emu5g.crypto.kdf import (

    derive_k_asme,

    derive_k_enb,

    derive_k_nas_enc_eps,

    derive_k_nas_int_eps,

)

from emu5g.epc.diameter import (

    DIAMETER_SUCCESS,

    build_s6a_air,

    build_s6a_ulr,

    decode_s6a_aia,

    decode_s6a_ula,

)

from emu5g.epc.gtpv2 import (

    CAUSE_REQUEST_ACCEPTED,

    IFACE_S10_MME_GTP_C,
    IFACE_S10_S3_N26,

    IFACE_S11_MME_GTP_C,

    IFACE_S11_SGW_GTP_C,

    IFACE_S1_U_ENB_GTP_U,

    IE_BEARER_CONTEXT,
    IE_F_CONTAINER,
    IE_F_TEID,
    IE_IMSI,
    IE_MM_CONTEXT,
    IE_PAA,

    MSG_CONTEXT_ACKNOWLEDGE,

    MSG_CONTEXT_REQUEST,

    MSG_CONTEXT_RESPONSE,

    MSG_CREATE_BEARER_REQUEST,
    MSG_CREATE_SESSION_REQUEST,
    MSG_DELETE_BEARER_REQUEST,

    MSG_DELETE_SESSION_REQUEST,

    MSG_DOWNLINK_DATA_NOTIFICATION,

    MSG_DOWNLINK_DATA_NOTIFICATION_ACK,
    MSG_FORWARD_RELOCATION_COMPLETE_ACK,
    MSG_FORWARD_RELOCATION_COMPLETE_NOTIFICATION,
    MSG_FORWARD_RELOCATION_REQUEST,
    MSG_FORWARD_RELOCATION_RESPONSE,

    MSG_MODIFY_BEARER_REQUEST,

    MSG_RELEASE_ACCESS_BEARERS_REQUEST,

    MSG_RELEASE_ACCESS_BEARERS_RESPONSE,

    build_gtpv2_msg,

    decode_f_container_ie,
    decode_f_teid_ie,
    decode_imsi_ie,
    decode_mm_context_eps_ie,

    decode_paa_ie,

    make_apn_ie,

    make_bearer_context_ie,

    make_bearer_qos_ie,

    make_cause_ie,

    make_ebi_ie,
    make_f_container_ie,

    make_f_teid_ie,

    make_imsi_ie,

    make_rat_type_ie,

    make_serving_network_ie,

    parse_gtpv2_msg,

    build_create_bearer_request,

    build_create_bearer_response,

    build_delete_bearer_request,

    build_delete_bearer_response,
    IE_IMSI,
    IE_MM_CONTEXT,
    decode_imsi_ie,
    decode_mm_context_eps_ie,
    make_mm_context_eps_ie,
    make_paa_ie,

)

from emu5g.epc.hss import HssNode

from emu5g.epc.nas import (

    CAUSE_EPS_SERVICES_NOT_ALLOWED,

    CAUSE_MAC_FAILURE,

    CAUSE_SECURITY_MODE_REJECTED,

    CAUSE_SYNCH_FAILURE,

    MSG_ACTIVATE_DEFAULT_EPS_BEARER_CONTEXT_REQUEST,

    MSG_ATTACH_ACCEPT,

    MSG_ATTACH_COMPLETE,

    MSG_ATTACH_REQUEST,

    MSG_AUTHENTICATION_FAILURE,

    MSG_AUTHENTICATION_RESPONSE,

    MSG_DETACH_ACCEPT,

    MSG_DETACH_REQUEST,

    MSG_ESM_INFORMATION_REQUEST,

    MSG_ESM_INFORMATION_RESPONSE,

    MSG_IDENTITY_RESPONSE,

    MSG_SECURITY_MODE_COMPLETE,

    MSG_SECURITY_MODE_REJECT,

    MSG_TRACKING_AREA_UPDATE_ACCEPT,

    MSG_TRACKING_AREA_UPDATE_COMPLETE,

    MSG_TRACKING_AREA_UPDATE_REQUEST,

    PROT_DISC_EMM,
    PROT_DISC_ESM,

    SEC_HDR_INTEGRITY_CIPHERED,

    SEC_HDR_INTEGRITY_NEW_SECURITY_CONTEXT,

    SEC_HDR_SERVICE_REQUEST,

    build_activate_default_eps_bearer_context_request,

    build_attach_accept,

    build_auth_reject,

    build_auth_request,

    build_detach_accept,

    build_detach_request_mt,

    build_esm_information_request,

    build_identity_request,

    build_security_mode_command,

    build_service_request,

    build_tracking_area_update_accept,

    decode_attach_complete,

    decode_attach_request,

    decode_auth_failure,

    decode_auth_response,

    decode_detach_accept,

    decode_detach_request_mo,

    decode_esm_information_response,

    decode_identity_response,

    decode_security_mode_command,

    decode_service_request,

    decode_tracking_area_update_request,

    unwrap_nas_security,

    wrap_nas_security,

)

from emu5g.epc.s1ap import (
    build_e_rab_modification_confirm,

    PROC_DOWNLINK_NAS_TRANSPORT,
    PROC_E_RAB_RELEASE,
    PROC_E_RAB_SETUP,

    PROC_INITIAL_CONTEXT_SETUP,

    PROC_INITIAL_UE_MESSAGE,

    PROC_PAGING,

    PROC_UE_CONTEXT_RELEASE,

    PROC_UE_CONTEXT_RELEASE_REQUEST,

    PROC_UPLINK_NAS_TRANSPORT,
    PROC_PATH_SWITCH_REQUEST,
    PROC_HANDOVER_PREPARATION,
    PROC_HANDOVER_RESOURCE_ALLOCATION,
    PROC_ENB_STATUS_TRANSFER,
    PROC_MME_STATUS_TRANSFER,
    PROC_HANDOVER_NOTIFICATION,

    build_downlink_nas_transport,

    build_enb_status_transfer,

    build_handover_command,

    build_handover_notify,

    build_handover_request,

    build_handover_request_ack,

    build_handover_required,

    build_initial_context_setup_request,

    build_mme_status_transfer,

    build_paging,

    build_path_switch_request,

    build_path_switch_request_ack,

    build_ue_context_release_command,

    build_ue_context_release_complete,

    decode_s1ap_pdu,

    build_e_rab_setup_request,

    build_e_rab_setup_response,

    build_e_rab_release_command,

    build_e_rab_release_response,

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

        sgw_node: Optional[Any] = None,

        sgw_ip: str = "127.0.0.22",

        sgw_s11_port: int = 2123,
        s10_port: Optional[int] = None,
        peer_mme_ip: Optional[str] = None,
        peer_mme_s10_port: int = 2123,
        n26_port: Optional[int] = None,

        enable_full_attach: bool = False,

        mcc: str = "001",

        mnc: str = "01",

        tac: int = 1,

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

        self.mcc = mcc

        self.mnc = mnc

        self.tac = tac

        self.hss_node = hss_node

        self.hss_ip = hss_ip

        self.hss_s6a_port = hss_s6a_port

        self.sgw_node = sgw_node

        self.sgw_ip = sgw_ip

        self.sgw_s11_port = sgw_s11_port
        self.s10_port = s10_port
        self.peer_mme_ip = peer_mme_ip
        self.peer_mme_s10_port = peer_mme_s10_port
        self._s10_transport: Optional[asyncio.DatagramTransport] = None
        self._pending_s10: Dict[int, asyncio.Future[bytes]] = {}
        self.n26_port = n26_port
        self._n26_transport: Optional[asyncio.DatagramTransport] = None
        self._n26_pending_ho: Dict[int, asyncio.Future[Dict[str, Any]]] = {}

        self.enable_full_attach = enable_full_attach or (sgw_node is not None)

        self.trace_callback = trace_callback

        self.local_clock = local_clock



        self._s1ap_server: Optional[asyncio.Server] = None

        self._s6a_server: Optional[asyncio.Server] = None

        self._s11_transport: Optional[asyncio.DatagramTransport] = None

        self.is_running: bool = False

        self.active_connections: List[asyncio.StreamWriter] = []
        self._client_tasks: set[asyncio.Task] = set()



        # UE Contexts: mme_ue_s1ap_id -> context dict

        self._next_mme_ue_id = 1

        self._gtp_seq = 1

        self.ue_contexts: Dict[int, Dict[str, Any]] = {}
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._pending_s11: Dict[int, asyncio.Future[bytes]] = {}
        self._enb_writers: Dict[int, asyncio.StreamWriter] = {}
        self._enb_writers_by_cell: Dict[int, asyncio.StreamWriter] = {}
        self._s1ap_writers: List[asyncio.StreamWriter] = []



    def _next_gtp_seq(self) -> int:
        seq = self._gtp_seq
        self._gtp_seq += 1
        return seq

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

        """Asynchronously process S1AP InitialUEMessage (Attach Request / Service Request) over S6a."""
        if nas_pdu and ((nas_pdu[0] >> 4) & 0x0F) == SEC_HDR_SERVICE_REQUEST:
            sr_info = decode_service_request(nas_pdu)
            target_ue_id = None
            for uid, c in self.ue_contexts.items():
                if c.get("ecm_state") == "ECM-IDLE" or c.get("state") == "ECM-IDLE":
                    target_ue_id = uid
                    break
            if target_ue_id is None and self.ue_contexts:
                target_ue_id = next(iter(self.ue_contexts.keys()))
            if target_ue_id is None:
                logger.error("MME: Service Request received but no UE context found")
                return 0, b""
            ctx = self.ue_contexts[target_ue_id]
            k_nas_int = ctx.get("k_nas_int")
            if k_nas_int:
                expected_mac = compute_nia2(
                    k_nas_int,
                    ctx["ul_nas_count"],
                    bearer=0,
                    direction=0,
                    message=nas_pdu[:2],
                )[:2]
                if sr_info.get("mac_short") != expected_mac:
                    logger.error(
                        f"MME: Service Request short MAC mismatch: got {sr_info.get('mac_short')!r}, expected {expected_mac!r}"
                    )
                    ctx["last_error"] = "SERVICE_REQUEST_MAC_MISMATCH"
                    return target_ue_id, b""
            ctx["ul_nas_count"] += 1
            ctx["enb_ue_s1ap_id"] = enb_ue_s1ap_id
            ctx["service_request_verified"] = True
            ctx["state"] = "SERVICE_REQUEST_ACCEPTED"
            ctx["ecm_state"] = "ECM-CONNECTED"
            k_enb = derive_k_enb(ctx["kasme"], ctx["ul_nas_count"]) if ctx.get("kasme") else b"\x00" * 32
            ctx["k_enb"] = k_enb
            s1ap_resp = build_initial_context_setup_request(
                mme_ue_s1ap_id=target_ue_id,
                enb_ue_s1ap_id=enb_ue_s1ap_id,
                erab_id=ctx.get("default_bearer_id", 5),
                qci=9,
                sgw_ip=ctx.get("sgw_s1u_ip", self.sgw_ip),
                sgw_teid=ctx.get("sgw_s1u_teid", 1001),
                nas_pdu=None,
                k_enb=k_enb,
            )
            return target_ue_id, s1ap_resp

        if nas_pdu and len(nas_pdu) >= 2 and (nas_pdu[0] & 0x0F) == PROT_DISC_EMM and nas_pdu[1] == MSG_TRACKING_AREA_UPDATE_REQUEST:
            tau_info = decode_tracking_area_update_request(nas_pdu)
            imsi = tau_info.get("imsi") or "001010000000001"
            self._emit_nas_trace(f"ue_{imsi}", f"mme{self.mme_id}", "TrackingAreaUpdateRequest", nas_pdu, nas_pdu)

            new_mme_ue_id = self.allocate_ue_context(enb_ue_s1ap_id)
            ctx = self.ue_contexts[new_mme_ue_id]
            ctx["imsi"] = imsi

            if self.peer_mme_ip:
                peer_addr = (self.peer_mme_ip, self.peer_mme_s10_port)
                seq_s10 = self._gtp_seq
                self._gtp_seq += 1
                ctx_req = build_gtpv2_msg(
                    msg_type=MSG_CONTEXT_REQUEST,
                    teid=0,
                    seq=seq_s10,
                    ies=[
                        make_imsi_ie(imsi),
                        make_f_teid_ie(IFACE_S10_MME_GTP_C, new_mme_ue_id, self.ip),
                    ],
                )
                ctx_resp_raw = await self.send_s10_request(ctx_req, "ContextRequest", seq_s10, peer_addr)
                ctx_resp = parse_gtpv2_msg(ctx_resp_raw)

                old_mme_s10_teid = 0
                sgw_s11_teid = 0
                for ie in ctx_resp["ies"]:
                    t = ie["type"]
                    v = ie["val"]
                    if t == IE_F_TEID:
                        f_info = decode_f_teid_ie(v)
                        iface = f_info.get("interface_type")
                        if iface == IFACE_S10_MME_GTP_C:
                            old_mme_s10_teid = f_info.get("teid", 0)
                        elif iface == IFACE_S11_SGW_GTP_C:
                            sgw_s11_teid = f_info.get("teid", 0)
                            if f_info.get("ipv4"):
                                self.sgw_ip = f_info["ipv4"]
                    elif t == IE_MM_CONTEXT:
                        mm = decode_mm_context_eps_ie(v)
                        ctx["kasme"] = mm["kasme"]
                        ctx["dl_nas_count"] = mm["dl_nas_count"]
                        ctx["ul_nas_count"] = mm["ul_nas_count"]
                        ctx["selected_cipher_alg"] = mm["cipher_alg"]
                        ctx["selected_integ_alg"] = mm["integ_alg"]
                        ctx["k_nas_enc"] = derive_k_nas_enc_eps(mm["kasme"], mm["cipher_alg"])
                        ctx["k_nas_int"] = derive_k_nas_int_eps(mm["kasme"], mm["integ_alg"])
                        ctx["security_active"] = True
                    elif t == IE_PAA:
                        ctx["ue_ip"] = decode_paa_ie(v)

                ctx["sgw_s11_teid"] = sgw_s11_teid
                ctx["s10_context_transferred"] = True

                ctx_ack = build_gtpv2_msg(
                    msg_type=MSG_CONTEXT_ACKNOWLEDGE,
                    teid=old_mme_s10_teid,
                    seq=ctx_resp["seq"],
                    ies=[make_cause_ie(CAUSE_REQUEST_ACCEPTED)],
                )
                self._send_s10_oneway(ctx_ack, "ContextAcknowledge", peer_addr)

                if sgw_s11_teid:
                    mb_seq = self._gtp_seq
                    self._gtp_seq += 1
                    mb_req = build_gtpv2_msg(
                        msg_type=MSG_MODIFY_BEARER_REQUEST,
                        teid=sgw_s11_teid,
                        seq=mb_seq,
                        ies=[make_f_teid_ie(IFACE_S11_MME_GTP_C, new_mme_ue_id, self.ip)],
                    )
                    await self.send_s11_request(mb_req, "ModifyBearerRequest", mb_seq)

            ctx["tmsi"] = ctx.get("tmsi") or (0x20000000 + new_mme_ue_id)
            tau_acc_plain = build_tracking_area_update_accept(
                update_result=0,
                m_tmsi=ctx["tmsi"],
                mmec=self.mme_code,
                mme_group_id=self.mme_group_id,
            )
            if ctx.get("security_active") and ctx.get("k_nas_int"):
                tau_acc_wire = wrap_nas_security(
                    plain_nas=tau_acc_plain,
                    k_nas_int=ctx["k_nas_int"],
                    k_nas_enc=ctx["k_nas_enc"],
                    count=ctx["dl_nas_count"],
                    bearer=0,
                    direction=1,
                    sec_hdr_type=SEC_HDR_INTEGRITY_CIPHERED,
                    cipher_alg=ctx["selected_cipher_alg"],
                    integ_alg=ctx["selected_integ_alg"],
                )
                ctx["dl_nas_count"] += 1
            else:
                tau_acc_wire = tau_acc_plain

            ctx["state"] = "TAU_ACCEPT_SENT"
            self._emit_nas_trace(f"mme{self.mme_id}", f"ue_{imsi}", "TrackingAreaUpdateAccept", tau_acc_wire, tau_acc_plain)
            s1ap_resp = build_downlink_nas_transport(
                mme_ue_s1ap_id=new_mme_ue_id,
                enb_ue_s1ap_id=enb_ue_s1ap_id,
                nas_pdu=tau_acc_wire,
            )
            return new_mme_ue_id, s1ap_resp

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

        # Check if this is a 4-byte EMM Service Request (TS 24.301 §8.2.25)

        sec_hdr = (nas_pdu[0] >> 4) & 0x0F

        if sec_hdr == SEC_HDR_SERVICE_REQUEST:

            sr_info = decode_service_request(nas_pdu)

            logger.info(f"MME: Received 4-byte Service Request from ENB-UE-ID {enb_ue_s1ap_id}, KSI={sr_info['ksi']}")

            # Find existing UE context in ECM-IDLE or attached state

            target_ue_id = None

            for uid, c in self.ue_contexts.items():

                if c.get("state") in ("ECM-IDLE", "SECURITY_ACTIVE", "ATTACHED", "INITIAL_CONTEXT_SETUP_ACK"):

                    target_ue_id = uid

                    break

            if target_ue_id is None:

                target_ue_id = self.allocate_ue_context(enb_ue_s1ap_id)

            ctx = self.ue_contexts[target_ue_id]

            ctx["enb_ue_s1ap_id"] = enb_ue_s1ap_id

            ctx["state"] = "ECM-CONNECTED"

            ctx["ecm_state"] = "ECM-CONNECTED"



            k_enb = derive_k_enb(ctx.get("kasme", b"\xcc" * 32), nas_count=ctx.get("ul_nas_count", 0))

            sgw_ip = ctx.get("sgw_s1u_ip", "127.0.0.22")

            sgw_teid = ctx.get("sgw_s1u_teid", 1001)



            s1ap_resp = build_initial_context_setup_request(

                mme_ue_s1ap_id=target_ue_id,

                enb_ue_s1ap_id=enb_ue_s1ap_id,

                erab_id=5,

                qci=9,

                sgw_ip=sgw_ip,

                sgw_teid=sgw_teid,

                nas_pdu=None,

                k_enb=k_enb,

            )

            return target_ue_id, s1ap_resp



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



        pd = plain_nas[0] & 0x0F

        if pd == PROT_DISC_ESM and len(plain_nas) >= 3:

            msg_type = plain_nas[2]

        elif len(plain_nas) > 1:

            msg_type = plain_nas[1]

        else:

            msg_type = plain_nas[0]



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



        # 3. EMM Security Mode Complete -> Send ESM Information Request if full attach enabled

        elif msg_type == MSG_SECURITY_MODE_COMPLETE:

            logger.info(f"Security Mode Complete received for IMSI {ctx['imsi']}")

            ctx["security_active"] = True

            ctx["state"] = "SECURITY_ACTIVE"

            if not self.enable_full_attach:

                return None



            esm_req_plain = build_esm_information_request(ebi=5, pti=1)

            esm_req_wire = wrap_nas_security(

                plain_nas=esm_req_plain,

                k_nas_int=ctx["k_nas_int"],

                k_nas_enc=ctx["k_nas_enc"],

                count=ctx["dl_nas_count"],

                bearer=0,

                direction=1,

                sec_hdr_type=SEC_HDR_INTEGRITY_CIPHERED,

                cipher_alg=ctx["selected_cipher_alg"],

                integ_alg=ctx["selected_integ_alg"],

            )

            ctx["dl_nas_count"] += 1

            ctx["state"] = "ESM_INFO_REQUESTED"

            return build_downlink_nas_transport(

                mme_ue_s1ap_id=mme_ue_s1ap_id,

                enb_ue_s1ap_id=enb_ue_s1ap_id,

                nas_pdu=esm_req_wire,

            )



        # 3b. ESM Information Response -> Send S6a ULR, GTPv2 CreateSession, and S1AP InitialContextSetupRequest

        elif msg_type == MSG_ESM_INFORMATION_RESPONSE:

            esm_info = decode_esm_information_response(plain_nas)

            apn = esm_info.get("apn") or "internet"

            ctx["apn"] = apn

            logger.info(f"ESM Information Response: APN={apn} for IMSI {ctx['imsi']}")



            # Step A: Update Location to HSS (TS 23.401: ESM Information BEFORE ULR/ULA)

            ulr_bytes = build_s6a_ulr(imsi=ctx["imsi"], plmn_id=ctx.get("plmn_bytes", b"\x00\xf1\x10"))

            if self.trace_callback:

                ts = self.local_clock.now_ms() if self.local_clock else int(time.time() * 1000)

                self.trace_callback({

                    "proto": "diameter",

                    "src": f"mme{self.mme_id}",

                    "dst": "hss",

                    "raw_hex": ulr_bytes.hex(),

                    "ts_sim_ms": ts,

                    "name": "Update-Location-Request",

                })

            if self.hss_node:

                ula_bytes = self.hss_node.handle_diameter_message(ulr_bytes)

                if self.trace_callback:

                    ts = self.local_clock.now_ms() if self.local_clock else int(time.time() * 1000)

                    self.trace_callback({

                        "proto": "diameter",

                        "src": "hss",

                        "dst": f"mme{self.mme_id}",

                        "raw_hex": ula_bytes.hex(),

                        "ts_sim_ms": ts,

                        "name": "Update-Location-Answer",

                    })



            # Step B: Create Session Request to SGW (GTPv2-C S11)

            b_ctx_req = make_bearer_context_ie(make_ebi_ie(5) + make_bearer_qos_ie(9))

            mme_s11_teid = mme_ue_s1ap_id

            cs_req = build_gtpv2_msg(

                msg_type=MSG_CREATE_SESSION_REQUEST,

                teid=0,

                seq=1,

                ies=[

                    make_imsi_ie(ctx["imsi"]),

                    make_serving_network_ie("001", "01"),

                    make_rat_type_ie(6),

                    make_f_teid_ie(IFACE_S11_MME_GTP_C, mme_s11_teid, self.ip),

                    make_apn_ie(apn),

                    b_ctx_req,

                ],

            )

            if self.trace_callback:

                ts = self.local_clock.now_ms() if self.local_clock else int(time.time() * 1000)

                self.trace_callback({

                    "proto": "gtpv2",

                    "src": f"mme{self.mme_id}",

                    "dst": "sgw",

                    "raw_hex": cs_req.hex(),

                    "ts_sim_ms": ts,

                    "name": "CreateSessionRequest",

                })



            sgw_s1u_teid = 1001

            sgw_s11_teid = 2001

            ue_ip = "10.45.0.2"



            if self.sgw_node:

                cs_resp = self.sgw_node.handle_s11_message(cs_req, (self.ip, self.s11_port))

                if cs_resp:

                    if self.trace_callback:

                        ts = self.local_clock.now_ms() if self.local_clock else int(time.time() * 1000)

                        self.trace_callback({

                            "proto": "gtpv2",

                            "src": "sgw",

                            "dst": f"mme{self.mme_id}",

                            "raw_hex": cs_resp.hex(),

                            "ts_sim_ms": ts,

                            "name": "CreateSessionResponse",

                        })

                    resp_info = parse_gtpv2_msg(cs_resp)

                    for ie in resp_info["ies"]:

                        if ie["type"] == IE_F_TEID:

                            f_info = decode_f_teid_ie(ie["val"])

                            sgw_s11_teid = f_info.get("teid", sgw_s11_teid)

                        elif ie["type"] == IE_BEARER_CONTEXT:

                            b_val = ie["val"]

                            idx = 0

                            while idx + 4 <= len(b_val):

                                t = b_val[idx]

                                l = struct.unpack(">H", b_val[idx + 1 : idx + 3])[0]

                                v = b_val[idx + 4 : idx + 4 + l]

                                if t == IE_F_TEID:

                                    f_info = decode_f_teid_ie(v)

                                    sgw_s1u_teid = f_info.get("teid", sgw_s1u_teid)

                                idx += 4 + l



            ctx["sgw_s11_teid"] = sgw_s11_teid

            ctx["sgw_s1u_teid"] = sgw_s1u_teid

            ctx["ue_ip"] = ue_ip



            # Step C: Derive K_eNB and Build Attach Accept + Activate Default Bearer Request

            k_enb = derive_k_enb(ctx["kasme"], nas_count=ctx["ul_nas_count"])

            ctx["k_enb"] = k_enb



            esm_act_req = build_activate_default_eps_bearer_context_request(

                ebi=5,

                pti=1,

                qci=9,

                apn=apn,

                ipv4_addr=ue_ip,

            )

            attach_acc_plain = build_attach_accept(

                mcc="001",

                mnc="01",

                tac=1,

                attach_result=1,

                esm_pdu=esm_act_req,

            )

            attach_acc_wire = wrap_nas_security(

                plain_nas=attach_acc_plain,

                k_nas_int=ctx["k_nas_int"],

                k_nas_enc=ctx["k_nas_enc"],

                count=ctx["dl_nas_count"],

                bearer=0,

                direction=1,

                sec_hdr_type=SEC_HDR_INTEGRITY_CIPHERED,

                cipher_alg=ctx["selected_cipher_alg"],

                integ_alg=ctx["selected_integ_alg"],

            )

            ctx["dl_nas_count"] += 1

            ctx["state"] = "INITIAL_CONTEXT_SETUP_SENT"



            # Step D: Send S1AP InitialContextSetupRequest

            init_ctxt_req = build_initial_context_setup_request(

                mme_ue_s1ap_id=mme_ue_s1ap_id,

                enb_ue_s1ap_id=enb_ue_s1ap_id,

                erab_id=5,

                qci=9,

                sgw_ip=self.sgw_ip,

                sgw_teid=sgw_s1u_teid,

                nas_pdu=attach_acc_wire,

                k_enb=k_enb,

            )

            return init_ctxt_req



        # 3c. EMM Attach Complete

        elif msg_type == MSG_ATTACH_COMPLETE:

            logger.info(f"Attach Complete received for IMSI {ctx['imsi']}")

            ctx["state"] = "ATTACHED"

            ctx["bearer_active"] = True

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



        # 6. EMM Tracking Area Update Request (Intra-MME TAU)

        elif msg_type == MSG_TRACKING_AREA_UPDATE_REQUEST:

            tau_info = decode_tracking_area_update_request(plain_nas)

            logger.info(f"MME: Received Tracking Area Update Request from IMSI {ctx.get('imsi')}")

            ctx["state"] = "ATTACHED"

            tau_acc = build_tracking_area_update_accept(update_result=0)

            if ctx.get("security_active"):

                tau_acc_wire = wrap_nas_security(

                    plain_nas=tau_acc,

                    k_nas_int=ctx["k_nas_int"],

                    k_nas_enc=ctx["k_nas_enc"],

                    count=ctx["dl_nas_count"],

                    bearer=0,

                    direction=1,

                    sec_hdr_type=SEC_HDR_INTEGRITY_CIPHERED,

                    cipher_alg=ctx["selected_cipher_alg"],

                    integ_alg=ctx["selected_integ_alg"],

                )

                ctx["dl_nas_count"] += 1

            else:

                tau_acc_wire = tau_acc

            return build_downlink_nas_transport(

                mme_ue_s1ap_id=mme_ue_s1ap_id,

                enb_ue_s1ap_id=enb_ue_s1ap_id,

                nas_pdu=tau_acc_wire,

            )



        # 6b. EMM Tracking Area Update Complete

        elif msg_type == MSG_TRACKING_AREA_UPDATE_COMPLETE:

            logger.info(f"MME: Tracking Area Update Complete received for IMSI {ctx.get('imsi')}")

            ctx["state"] = "ATTACHED"

            return None



        # 7. EMM Detach Request (UE-initiated / MO Detach)

        elif msg_type == MSG_DETACH_REQUEST:

            det_info = decode_detach_request_mo(plain_nas)

            switch_off = det_info.get("switch_off", 0)

            logger.info(f"MME: Received Detach Request MO (switch_off={switch_off}) for IMSI {ctx.get('imsi')}")

            ctx["state"] = "DETACHED"



            # Delete Session at SGW

            if self.sgw_node and ctx.get("sgw_s11_teid"):

                del_req = build_gtpv2_msg(

                    msg_type=MSG_DELETE_SESSION_REQUEST,

                    teid=ctx["sgw_s11_teid"],

                    seq=self._gtp_seq,

                )

                self._gtp_seq += 1

                self.sgw_node.handle_s11_message(del_req, (self.ip, self.s11_port))



            if switch_off == 1:

                return None

            else:

                det_acc = build_detach_accept()

                if ctx.get("security_active"):

                    det_acc = wrap_nas_security(

                        plain_nas=det_acc,

                        k_nas_int=ctx["k_nas_int"],

                        k_nas_enc=ctx["k_nas_enc"],

                        count=ctx["dl_nas_count"],

                        bearer=0,

                        direction=1,

                        sec_hdr_type=SEC_HDR_INTEGRITY_CIPHERED,

                        cipher_alg=ctx["selected_cipher_alg"],

                        integ_alg=ctx["selected_integ_alg"],

                    )

                    ctx["dl_nas_count"] += 1

                return build_downlink_nas_transport(

                    mme_ue_s1ap_id=mme_ue_s1ap_id,

                    enb_ue_s1ap_id=enb_ue_s1ap_id,

                    nas_pdu=det_acc,

                )



        # 7b. EMM Detach Accept (UE response to Network-initiated Detach)

        elif msg_type == MSG_DETACH_ACCEPT:

            logger.info(f"MME: Received Detach Accept from UE {ctx.get('imsi')}")

            ctx["state"] = "DETACHED"

            if self.sgw_node and ctx.get("sgw_s11_teid"):

                del_req = build_gtpv2_msg(

                    msg_type=MSG_DELETE_SESSION_REQUEST,

                    teid=ctx["sgw_s11_teid"],

                    seq=self._gtp_seq,

                )

                self._gtp_seq += 1

                self.sgw_node.handle_s11_message(del_req, (self.ip, self.s11_port))

            return None



        return None



    def process_initial_context_setup_response(

        self,

        mme_ue_s1ap_id: int,

        enb_ue_s1ap_id: int,

        enb_ip: str,

        enb_teid: int,

    ) -> None:

        """Handle S1AP InitialContextSetupResponse from eNodeB and trigger Modify Bearer."""

        if mme_ue_s1ap_id not in self.ue_contexts:

            return

        ctx = self.ue_contexts[mme_ue_s1ap_id]

        ctx["enb_s1u_ip"] = enb_ip

        ctx["enb_s1u_teid"] = enb_teid

        ctx["state"] = "INITIAL_CONTEXT_SETUP_ACK"



        # Trigger Modify Bearer Request to SGW

        if self.sgw_node and ctx.get("sgw_s11_teid"):

            mb_b_ctx = make_bearer_context_ie(

                make_ebi_ie(5) + make_f_teid_ie(IFACE_S1_U_ENB_GTP_U, enb_teid, enb_ip)

            )

            mb_req = build_gtpv2_msg(

                msg_type=MSG_MODIFY_BEARER_REQUEST,

                teid=ctx["sgw_s11_teid"],

                seq=2,

                ies=[mb_b_ctx],

            )

            if self.trace_callback:

                ts = self.local_clock.now_ms() if self.local_clock else int(time.time() * 1000)

                self.trace_callback({

                    "proto": "gtpv2",

                    "src": f"mme{self.mme_id}",

                    "dst": "sgw",

                    "raw_hex": mb_req.hex(),

                    "ts_sim_ms": ts,

                    "name": "ModifyBearerRequest",

                })

            mb_resp = self.sgw_node.handle_s11_message(mb_req, (self.ip, self.s11_port))

            if mb_resp and self.trace_callback:

                ts = self.local_clock.now_ms() if self.local_clock else int(time.time() * 1000)

                self.trace_callback({

                    "proto": "gtpv2",

                    "src": "sgw",

                    "dst": f"mme{self.mme_id}",

                    "raw_hex": mb_resp.hex(),

                    "ts_sim_ms": ts,

                    "name": "ModifyBearerResponse",

                })



    def process_ue_context_release_request(

        self,

        mme_ue_s1ap_id: int,

        enb_ue_s1ap_id: int,

        cause_group: str = "radioNetwork",

        cause_value: str = "user-inactivity",

    ) -> Tuple[bytes, Optional[bytes]]:

        """Handle S1AP UEContextReleaseRequest from eNodeB.



        Per TS 23.401 §5.3.5:

        1. Sends Release Access Bearers Request to SGW over S11.

        2. Transitions UE state to ECM-IDLE.

        3. Returns (S1AP UEContextReleaseCommand, GTPv2-C ReleaseAccessBearersRequest).

        """

        ctx = self.ue_contexts.get(mme_ue_s1ap_id)

        gtpv2_rel_req = None

        if ctx:

            ctx["state"] = "ECM-IDLE"

            ctx["ecm_state"] = "ECM-IDLE"

            if self.sgw_node and ctx.get("sgw_s11_teid"):

                gtpv2_rel_req = build_gtpv2_msg(

                    msg_type=MSG_RELEASE_ACCESS_BEARERS_REQUEST,

                    teid=ctx["sgw_s11_teid"],

                    seq=self._gtp_seq,

                )

                self._gtp_seq += 1

                if self.trace_callback:

                    ts = self.local_clock.now_ms() if self.local_clock else int(time.time() * 1000)

                    self.trace_callback({

                        "proto": "gtpv2",

                        "src": f"mme{self.mme_id}",

                        "dst": "sgw",

                        "raw_hex": gtpv2_rel_req.hex(),

                        "ts_sim_ms": ts,

                        "name": "ReleaseAccessBearersRequest",

                    })

                rel_resp = self.sgw_node.handle_s11_message(gtpv2_rel_req, (self.ip, self.s11_port))

                if rel_resp and self.trace_callback:

                    ts = self.local_clock.now_ms() if self.local_clock else int(time.time() * 1000)

                    self.trace_callback({

                        "proto": "gtpv2",

                        "src": "sgw",

                        "dst": f"mme{self.mme_id}",

                        "raw_hex": rel_resp.hex(),

                        "ts_sim_ms": ts,

                        "name": "ReleaseAccessBearersResponse",

                    })



        s1ap_cmd = build_ue_context_release_command(

            mme_ue_s1ap_id=mme_ue_s1ap_id,

            enb_ue_s1ap_id=enb_ue_s1ap_id,

            cause_group="nas",

            cause_value="normal-release",

        )

        return s1ap_cmd, gtpv2_rel_req



    def process_ue_context_release_complete(

        self,

        mme_ue_s1ap_id: int,

        enb_ue_s1ap_id: int,

    ) -> None:

        """Handle S1AP UEContextReleaseComplete from eNodeB."""

        ctx = self.ue_contexts.get(mme_ue_s1ap_id)

        if ctx:

            ctx["enb_ue_s1ap_id"] = None

            ctx["state"] = "ECM-IDLE"

            ctx["ecm_state"] = "ECM-IDLE"



    def handle_downlink_data_notification(

        self,

        ddn_raw: bytes,

    ) -> Tuple[bytes, bytes]:

        """Handle GTPv2-C Downlink Data Notification from SGW.



        Per TS 23.401 §5.3.4.3:

        1. Sends Downlink Data Notification Acknowledge to SGW.

        2. Sends S1AP Paging to eNodeB.

        Returns (gtpv2_ddn_ack, s1ap_paging).

        """

        msg = parse_gtpv2_msg(ddn_raw)

        mme_teid = msg["teid"]

        seq = msg["seq"]



        ctx = None

        if mme_teid in self.ue_contexts:

            ctx = self.ue_contexts[mme_teid]

        else:

            for c in self.ue_contexts.values():

                if c.get("sgw_s11_teid"):

                    ctx = c

                    break



        sgw_teid = ctx.get("sgw_s11_teid", 0) if ctx else 0

        ddn_ack = build_gtpv2_msg(

            msg_type=MSG_DOWNLINK_DATA_NOTIFICATION_ACK,

            teid=sgw_teid,

            seq=seq,

            ies=[make_cause_ie(CAUSE_REQUEST_ACCEPTED)],

        )



        s1ap_paging = build_paging(

            ue_identity_index=123,

            mmec=self.mme_code,

            m_tmsi=ctx.get("tmsi", 1) if ctx else 1,

            mcc=self.mcc,

            mnc=self.mnc,

            tac=self.tac,

        )

        return ddn_ack, s1ap_paging



    def process_inter_mme_tau(

        self,

        old_mme: "MmeNode",

        enb_ue_s1ap_id: int,

        tau_req_nas: bytes,

    ) -> Tuple[int, bytes, bytes, bytes, bytes]:

        """Perform Inter-MME Tracking Area Update per TS 23.401 §5.3.3.1.



        Steps:

        1. New MME allocates context and sends GTPv2-C S10 Context Request to Old MME.

        2. Old MME replies with S10 Context Response carrying IMSI, K_ASME, SGW S11 TEID.

        3. New MME sends S10 Context Acknowledge to Old MME.

        4. New MME sends S11 Modify Bearer Request to SGW to update MME F-TEID.

        5. New MME returns (new_mme_ue_id, s10_ctx_req, s10_ctx_resp, s10_ctx_ack, s1ap_tau_acc).

        """

        tau_info = decode_tracking_area_update_request(tau_req_nas)

        imsi = tau_info.get("imsi") or "001010000000001"



        new_mme_ue_id = self.allocate_ue_context(enb_ue_s1ap_id)

        ctx = self.ue_contexts[new_mme_ue_id]

        ctx["imsi"] = imsi



        # 1. S10 Context Request (New MME -> Old MME)

        old_mme_teid = 0

        old_ctx = None

        for uid, c in old_mme.ue_contexts.items():

            if c.get("imsi") == imsi:

                old_mme_teid = uid

                old_ctx = c

                break



        ctx_req = build_gtpv2_msg(

            msg_type=MSG_CONTEXT_REQUEST,

            teid=old_mme_teid,

            seq=self._gtp_seq,

            ies=[

                make_imsi_ie(imsi),

                make_f_teid_ie(IFACE_S10_MME_GTP_C, new_mme_ue_id, self.ip),

            ],

        )

        self._gtp_seq += 1



        # 2. S10 Context Response (Old MME -> New MME)

        sgw_s11_teid = old_ctx.get("sgw_s11_teid", 1001) if old_ctx else 1001

        kasme = old_ctx.get("kasme", b"\xcc" * 32) if old_ctx else b"\xcc" * 32

        ctx["kasme"] = kasme

        ctx["sgw_s11_teid"] = sgw_s11_teid

        ctx["k_nas_enc"] = derive_k_nas_enc_eps(kasme, ctx["selected_cipher_alg"])

        ctx["k_nas_int"] = derive_k_nas_int_eps(kasme, ctx["selected_integ_alg"])

        ctx["security_active"] = True



        ctx_resp = build_gtpv2_msg(

            msg_type=MSG_CONTEXT_RESPONSE,

            teid=new_mme_ue_id,

            seq=self._gtp_seq,

            ies=[

                make_cause_ie(CAUSE_REQUEST_ACCEPTED),

                make_imsi_ie(imsi),

                make_f_teid_ie(IFACE_S10_MME_GTP_C, old_mme_teid, old_mme.ip),

                make_f_teid_ie(IFACE_S11_SGW_GTP_C, sgw_s11_teid, "127.0.0.22"),

            ],

        )



        # 3. S10 Context Acknowledge (New MME -> Old MME)

        ctx_ack = build_gtpv2_msg(

            msg_type=MSG_CONTEXT_ACKNOWLEDGE,

            teid=old_mme_teid,

            seq=self._gtp_seq,

            ies=[make_cause_ie(CAUSE_REQUEST_ACCEPTED)],

        )



        # 4. S11 Modify Bearer Request (New MME -> SGW)

        if self.sgw_node:

            mb_req = build_gtpv2_msg(

                msg_type=MSG_MODIFY_BEARER_REQUEST,

                teid=sgw_s11_teid,

                seq=self._gtp_seq,

                ies=[make_f_teid_ie(IFACE_S11_MME_GTP_C, new_mme_ue_id, self.ip)],

            )

            self.sgw_node.handle_s11_message(mb_req, (self.ip, self.s11_port))



        ctx["state"] = "ATTACHED"



        # 5. S1AP DownlinkNASTransport carrying Tracking Area Update Accept

        tau_acc = build_tracking_area_update_accept(update_result=0)

        tau_acc_wire = wrap_nas_security(

            plain_nas=tau_acc,

            k_nas_int=ctx["k_nas_int"],

            k_nas_enc=ctx["k_nas_enc"],

            count=ctx["dl_nas_count"],

            bearer=0,

            direction=1,

            sec_hdr_type=SEC_HDR_INTEGRITY_CIPHERED,

            cipher_alg=ctx["selected_cipher_alg"],

            integ_alg=ctx["selected_integ_alg"],

        )

        ctx["dl_nas_count"] += 1



        s1ap_tau_acc = build_downlink_nas_transport(

            mme_ue_s1ap_id=new_mme_ue_id,

            enb_ue_s1ap_id=enb_ue_s1ap_id,

            nas_pdu=tau_acc_wire,

        )

        return new_mme_ue_id, ctx_req, ctx_resp, ctx_ack, s1ap_tau_acc



    def trigger_network_initiated_detach(

        self,

        mme_ue_s1ap_id: int,

        detach_type: int = 1,

    ) -> bytes:

        """Trigger Network-initiated Detach towards UE (TS 23.401 §5.3.8.3)."""

        ctx = self.ue_contexts[mme_ue_s1ap_id]

        enb_ue_id = ctx.get("enb_ue_s1ap_id", 1)

        det_mt = build_detach_request_mt(detach_type=detach_type)

        if ctx.get("security_active"):

            det_mt_wire = wrap_nas_security(

                plain_nas=det_mt,

                k_nas_int=ctx["k_nas_int"],

                k_nas_enc=ctx["k_nas_enc"],

                count=ctx["dl_nas_count"],

                bearer=0,

                direction=1,

                sec_hdr_type=SEC_HDR_INTEGRITY_CIPHERED,

                cipher_alg=ctx["selected_cipher_alg"],

                integ_alg=ctx["selected_integ_alg"],

            )

            ctx["dl_nas_count"] += 1

        else:

            det_mt_wire = det_mt

        ctx["state"] = "DETACH_REQUEST_SENT"

        return build_downlink_nas_transport(

            mme_ue_s1ap_id=mme_ue_s1ap_id,

            enb_ue_s1ap_id=enb_ue_id,

            nas_pdu=det_mt_wire,

        )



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



    def _emit_nas_trace(self, src: str, dst: str, name: str, raw_wire: bytes, plain_nas: Optional[bytes] = None) -> None:
        if not self.trace_callback:
            return
        ts = self.local_clock.now_ms() if self.local_clock else int(time.time() * 1000)
        ev: Dict[str, Any] = {
            "proto": "nas-eps",
            "src": src,
            "dst": dst,
            "raw_hex": raw_wire.hex(),
            "ts_sim_ms": ts,
            "name": name,
        }
        if plain_nas is not None and plain_nas != raw_wire:
            ev["plain_hex"] = plain_nas.hex()
        self.trace_callback(ev)

    async def send_s11_request(self, req_bytes: bytes, msg_name: str, seq: int) -> bytes:
        """Send GTPv2-C request over real UDP S11 socket to SGW and await response."""
        if self._s11_transport is None or self._loop is None:
            raise RuntimeError("MME S11 UDP transport not started")
        fut: asyncio.Future[bytes] = self._loop.create_future()
        self._pending_s11[seq] = fut
        if self.trace_callback:
            ts = self.local_clock.now_ms() if self.local_clock else int(time.time() * 1000)
            self.trace_callback({
                "proto": "gtpv2",
                "src": f"mme{self.mme_id}",
                "dst": "sgw",
                "raw_hex": req_bytes.hex(),
                "ts_sim_ms": ts,
                "name": msg_name,
                "l4": {"src": f"{self.ip}:2123", "dst": f"{self.sgw_ip}:2123"},
            })
        self._s11_transport.sendto(req_bytes, (self.sgw_ip, self.sgw_s11_port))
        try:
            return await asyncio.wait_for(fut, timeout=3.0)
        finally:
            self._pending_s11.pop(seq, None)

    async def process_uplink_nas_transport_async(
        self,
        mme_ue_s1ap_id: int,
        enb_ue_s1ap_id: int,
        nas_pdu: bytes,
    ) -> Optional[bytes]:
        """Async real-socket handler for S1AP UplinkNASTransport (S6a TCP + S11 UDP)."""
        if mme_ue_s1ap_id not in self.ue_contexts:
            logger.error(f"Unknown MME-UE-S1AP-ID {mme_ue_s1ap_id}")
            return None
        ctx = self.ue_contexts[mme_ue_s1ap_id]
        if not nas_pdu:
            return None

        sec_hdr = (nas_pdu[0] >> 4) & 0x0F
        plain_nas = nas_pdu
        if sec_hdr != 0:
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
                logger.error(f"NAS integrity verification failed for UE {mme_ue_s1ap_id}")
                ctx["last_error"] = "MAC_VERIFICATION_FAILED"
                return None
            ctx["ul_nas_count"] += 1

        pd = plain_nas[0] & 0x0F
        if pd == PROT_DISC_ESM and len(plain_nas) >= 3:
            msg_type = plain_nas[2]
        elif len(plain_nas) > 1:
            msg_type = plain_nas[1]
        else:
            msg_type = plain_nas[0]

        if msg_type == MSG_AUTHENTICATION_RESPONSE:
            resp_info = decode_auth_response(plain_nas)
            if resp_info.get("res") == ctx["xres"]:
                ctx["state"] = "AUTH_SUCCESS"
                smc_plain = build_security_mode_command(
                    cipher_alg=ctx["selected_cipher_alg"],
                    integ_alg=ctx["selected_integ_alg"],
                    eksi=1,
                    ue_sec_cap=b"\xf0\x70",
                )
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
            ctx["state"] = "AUTH_REJECTED"
            ctx["last_error"] = "RES_MISMATCH"
            return build_downlink_nas_transport(
                mme_ue_s1ap_id=mme_ue_s1ap_id,
                enb_ue_s1ap_id=enb_ue_s1ap_id,
                nas_pdu=build_auth_reject(),
            )

        if msg_type == MSG_SECURITY_MODE_COMPLETE:
            logger.info(f"Security Mode Complete received for IMSI {ctx['imsi']}")
            ctx["security_active"] = True
            ctx["state"] = "SECURITY_ACTIVE"
            if not self.enable_full_attach:
                return None

            # TS 23.401 §5.3.2.1: Request ESM Information (APN) BEFORE S6a ULR
            esm_req_plain = build_esm_information_request(ebi=0, pti=1)
            esm_req_wire = wrap_nas_security(
                plain_nas=esm_req_plain,
                k_nas_int=ctx["k_nas_int"],
                k_nas_enc=ctx["k_nas_enc"],
                count=ctx["dl_nas_count"],
                bearer=0,
                direction=1,
                sec_hdr_type=SEC_HDR_INTEGRITY_CIPHERED,
                cipher_alg=ctx["selected_cipher_alg"],
                integ_alg=ctx["selected_integ_alg"],
            )
            ctx["dl_nas_count"] += 1
            ctx["state"] = "ESM_INFO_REQUESTED"
            self._emit_nas_trace(f"mme{self.mme_id}", f"ue_{ctx['imsi']}", "ESMInformationRequest", esm_req_wire, esm_req_plain)
            return build_downlink_nas_transport(
                mme_ue_s1ap_id=mme_ue_s1ap_id,
                enb_ue_s1ap_id=enb_ue_s1ap_id,
                nas_pdu=esm_req_wire,
            )

        if msg_type == MSG_ESM_INFORMATION_RESPONSE:
            self._emit_nas_trace(f"ue_{ctx['imsi']}", f"mme{self.mme_id}", "ESMInformationResponse", nas_pdu, plain_nas)
            esm_info = decode_esm_information_response(plain_nas)
            apn = esm_info.get("apn") or "internet"
            ctx["apn"] = apn
            logger.info(f"ESM Information Response: APN={apn} for IMSI {ctx['imsi']}")

            # Step A: Diameter S6a Update-Location-Request/Answer over real TCP socket
            ulr_bytes = build_s6a_ulr(imsi=ctx["imsi"], plmn_id=ctx.get("plmn_bytes", b"\x00\xf1\x10"))
            ula_bytes = await self.query_hss_s6a(ulr_bytes)
            ula_info = decode_s6a_ula(ula_bytes)
            if ula_info.get("result_code") != DIAMETER_SUCCESS:
                logger.error(f"HSS ULA rejected for IMSI {ctx['imsi']}: {ula_info}")
                ctx["state"] = "ULR_REJECTED"
                return None

            # Step B: GTPv2-C Create Session Request/Response over real UDP S11 socket
            seq = self._gtp_seq
            self._gtp_seq += 1
            b_ctx_req = make_bearer_context_ie(make_ebi_ie(5) + make_bearer_qos_ie(9))
            mme_s11_teid = mme_ue_s1ap_id
            cs_req = build_gtpv2_msg(
                msg_type=MSG_CREATE_SESSION_REQUEST,
                teid=0,
                seq=seq,
                ies=[
                    make_imsi_ie(ctx["imsi"]),
                    make_serving_network_ie(self.mcc, self.mnc),
                    make_rat_type_ie(6),
                    make_f_teid_ie(IFACE_S11_MME_GTP_C, mme_s11_teid, self.ip),
                    make_apn_ie(apn),
                    b_ctx_req,
                ],
            )
            cs_resp = await self.send_s11_request(cs_req, "CreateSessionRequest", seq)
            resp_info = parse_gtpv2_msg(cs_resp)

            sgw_s11_teid = 0
            sgw_s1u_teid = 0
            ue_ip = None
            for ie in resp_info["ies"]:
                if ie["type"] == IE_PAA:
                    ue_ip = decode_paa_ie(ie["val"])
                elif ie["type"] == IE_F_TEID:
                    f_info = decode_f_teid_ie(ie["val"])
                    sgw_s11_teid = f_info.get("teid", sgw_s11_teid)
                elif ie["type"] == IE_BEARER_CONTEXT:
                    b_val = ie["val"]
                    idx = 0
                    while idx + 4 <= len(b_val):
                        t = b_val[idx]
                        l = struct.unpack(">H", b_val[idx + 1 : idx + 3])[0]
                        v = b_val[idx + 4 : idx + 4 + l]
                        if t == IE_F_TEID:
                            f_info = decode_f_teid_ie(v)
                            sgw_s1u_teid = f_info.get("teid", sgw_s1u_teid)
                        idx += 4 + l

            ue_ip = ue_ip or "10.45.0.2"
            ctx["sgw_s11_teid"] = sgw_s11_teid
            ctx["sgw_s1u_teid"] = sgw_s1u_teid
            ctx["sgw_s1u_ip"] = self.sgw_ip
            ctx["ue_ip"] = ue_ip
            ctx["default_bearer_id"] = 5
            ctx["tmsi"] = 0x10000000 + mme_ue_s1ap_id

            # Step C: Derive K_eNB & Build Attach Accept + Activate Default EPS Bearer Context Request
            k_enb = derive_k_enb(ctx["kasme"], nas_count=ctx["ul_nas_count"])
            ctx["k_enb"] = k_enb

            esm_act_req = build_activate_default_eps_bearer_context_request(
                ebi=5,
                pti=1,
                qci=9,
                apn=apn,
                ipv4_addr=ue_ip,
            )
            attach_acc_plain = build_attach_accept(
                mcc=self.mcc,
                mnc=self.mnc,
                tac=self.tac,
                attach_result=1,
                esm_pdu=esm_act_req,
                m_tmsi=ctx["tmsi"],
                mmec=self.mme_code,
                mme_group_id=self.mme_group_id,
            )
            attach_acc_wire = wrap_nas_security(
                plain_nas=attach_acc_plain,
                k_nas_int=ctx["k_nas_int"],
                k_nas_enc=ctx["k_nas_enc"],
                count=ctx["dl_nas_count"],
                bearer=0,
                direction=1,
                sec_hdr_type=SEC_HDR_INTEGRITY_CIPHERED,
                cipher_alg=ctx["selected_cipher_alg"],
                integ_alg=ctx["selected_integ_alg"],
            )
            ctx["dl_nas_count"] += 1
            ctx["state"] = "INITIAL_CONTEXT_SETUP_SENT"
            self._emit_nas_trace(f"mme{self.mme_id}", f"ue_{ctx['imsi']}", "AttachAccept", attach_acc_wire, attach_acc_plain)

            return build_initial_context_setup_request(
                mme_ue_s1ap_id=mme_ue_s1ap_id,
                enb_ue_s1ap_id=enb_ue_s1ap_id,
                erab_id=5,
                qci=9,
                sgw_ip=self.sgw_ip,
                sgw_teid=sgw_s1u_teid,
                nas_pdu=attach_acc_wire,
                k_enb=k_enb,
            )

        if msg_type == MSG_ATTACH_COMPLETE:
            self._emit_nas_trace(f"ue_{ctx['imsi']}", f"mme{self.mme_id}", "AttachComplete", nas_pdu, plain_nas)
            logger.info(f"Attach Complete received for IMSI {ctx['imsi']}")
            ctx["attach_complete_received"] = True
            ctx["bearer_active"] = True
            ctx["state"] = "ATTACHED"
            ctx["ecm_state"] = "ECM-CONNECTED"
            return None

        if msg_type == MSG_TRACKING_AREA_UPDATE_COMPLETE:
            self._emit_nas_trace(f"ue_{ctx['imsi']}", f"mme{self.mme_id}", "TrackingAreaUpdateComplete", nas_pdu, plain_nas)
            ctx["tau_complete_received"] = True
            ctx["state"] = "ATTACHED"
            ctx["ecm_state"] = "ECM-CONNECTED"
            ctx["bearer_active"] = True
            return None

        if msg_type == MSG_DETACH_REQUEST:
            self._emit_nas_trace(f"ue_{ctx['imsi']}", f"mme{self.mme_id}", "DetachRequest", nas_pdu, plain_nas)
            det_info = decode_detach_request_mo(plain_nas)
            switch_off = det_info.get("switch_off", 0)
            if ctx.get("sgw_s11_teid"):
                del_seq = self._gtp_seq
                self._gtp_seq += 1
                del_req = build_gtpv2_msg(
                    msg_type=MSG_DELETE_SESSION_REQUEST,
                    teid=ctx["sgw_s11_teid"],
                    seq=del_seq,
                )
                await self.send_s11_request(del_req, "DeleteSessionRequest", del_seq)
            ctx["state"] = "DETACHED"
            ctx["ecm_state"] = "ECM-IDLE"
            ctx["bearer_active"] = False
            ctx["switch_off_detach"] = bool(switch_off)
            if switch_off == 1:
                return None
            det_acc_plain = build_detach_accept()
            if ctx.get("security_active") and ctx.get("k_nas_int"):
                det_acc_wire = wrap_nas_security(
                    plain_nas=det_acc_plain,
                    k_nas_int=ctx["k_nas_int"],
                    k_nas_enc=ctx["k_nas_enc"],
                    count=ctx["dl_nas_count"],
                    bearer=0,
                    direction=1,
                    sec_hdr_type=SEC_HDR_INTEGRITY_CIPHERED,
                    cipher_alg=ctx["selected_cipher_alg"],
                    integ_alg=ctx["selected_integ_alg"],
                )
                ctx["dl_nas_count"] += 1
            else:
                det_acc_wire = det_acc_plain
            self._emit_nas_trace(f"mme{self.mme_id}", f"ue_{ctx['imsi']}", "DetachAccept", det_acc_wire, det_acc_plain)
            return build_downlink_nas_transport(
                mme_ue_s1ap_id=mme_ue_s1ap_id,
                enb_ue_s1ap_id=enb_ue_s1ap_id,
                nas_pdu=det_acc_wire,
            )

        if msg_type == MSG_DETACH_ACCEPT:
            self._emit_nas_trace(f"ue_{ctx['imsi']}", f"mme{self.mme_id}", "DetachAccept", nas_pdu, plain_nas)
            if ctx.get("sgw_s11_teid"):
                del_seq = self._gtp_seq
                self._gtp_seq += 1
                del_req = build_gtpv2_msg(
                    msg_type=MSG_DELETE_SESSION_REQUEST,
                    teid=ctx["sgw_s11_teid"],
                    seq=del_seq,
                )
                await self.send_s11_request(del_req, "DeleteSessionRequest", del_seq)
            ctx["state"] = "DETACHED"
            ctx["ecm_state"] = "ECM-IDLE"
            ctx["bearer_active"] = False
            ctx["detach_accept_received"] = True
            return None

        return None

    async def process_initial_context_setup_response_async(
        self,
        mme_ue_s1ap_id: int,
        enb_ue_s1ap_id: int,
        enb_ip: str,
        enb_teid: int,
    ) -> None:
        """Async real-socket handler for S1AP InitialContextSetupResponse -> UDP S11 Modify Bearer."""
        if mme_ue_s1ap_id not in self.ue_contexts:
            return
        ctx = self.ue_contexts[mme_ue_s1ap_id]
        ctx["enb_s1u_ip"] = enb_ip
        ctx["enb_s1u_teid"] = enb_teid
        ctx["ics_ack_received"] = True

        if ctx.get("sgw_s11_teid"):
            seq = self._gtp_seq
            self._gtp_seq += 1
            mb_b_ctx = make_bearer_context_ie(
                make_ebi_ie(5) + make_f_teid_ie(IFACE_S1_U_ENB_GTP_U, enb_teid, enb_ip)
            )
            mb_req = build_gtpv2_msg(
                msg_type=MSG_MODIFY_BEARER_REQUEST,
                teid=ctx["sgw_s11_teid"],
                seq=seq,
                ies=[mb_b_ctx],
            )
            await self.send_s11_request(mb_req, "ModifyBearerRequest", seq)
            ctx["modify_bearer_done"] = True
            ctx["bearer_active"] = True
            if ctx.get("attach_complete_received") or ctx.get("service_request_verified"):
                ctx["state"] = "ATTACHED"
                ctx["ecm_state"] = "ECM-CONNECTED"
            elif ctx.get("state") != "ATTACHED":
                ctx["state"] = "INITIAL_CONTEXT_SETUP_ACK"

    async def process_ue_context_release_request_async(
        self,
        mme_ue_s1ap_id: int,
        enb_ue_s1ap_id: int,
    ) -> bytes:
        """Async real-socket handler: S1AP UEContextReleaseRequest -> UDP S11 Release Access Bearers -> UEContextReleaseCommand."""
        ctx = self.ue_contexts.get(mme_ue_s1ap_id)
        if ctx and ctx.get("sgw_s11_teid"):
            seq = self._gtp_seq
            self._gtp_seq += 1
            rel_req = build_gtpv2_msg(
                msg_type=MSG_RELEASE_ACCESS_BEARERS_REQUEST,
                teid=ctx["sgw_s11_teid"],
                seq=seq,
            )
            await self.send_s11_request(rel_req, "ReleaseAccessBearersRequest", seq)
            ctx["state"] = "ECM-IDLE"
            ctx["ecm_state"] = "ECM-IDLE"

        return build_ue_context_release_command(
            mme_ue_s1ap_id=mme_ue_s1ap_id,
            enb_ue_s1ap_id=enb_ue_s1ap_id,
            cause_group="radioNetwork",
            cause_value="user-inactivity",
        )

    async def _handle_ddn_async(self, data: bytes, addr: Tuple[str, int]) -> None:
        """Async real-socket handler: UDP S11 DDN -> UDP S11 DDN Ack -> TCP S1AP Paging to eNBs."""
        ddn_ack, s1ap_paging = self.handle_downlink_data_notification(data)
        if self._s11_transport:
            if self.trace_callback:
                ts = self.local_clock.now_ms() if self.local_clock else int(time.time() * 1000)
                self.trace_callback({
                    "proto": "gtpv2",
                    "src": f"mme{self.mme_id}",
                    "dst": "sgw",
                    "raw_hex": ddn_ack.hex(),
                    "ts_sim_ms": ts,
                    "name": "DownlinkDataNotificationAck",
                    "l4": {"src": f"{self.ip}:2123", "dst": f"{addr[0]}:2123"},
                })
            self._s11_transport.sendto(ddn_ack, addr)

        for w in list(self._s1ap_writers):
            if not w.is_closing():
                self._emit_s1ap_trace(w, "Paging", s1ap_paging, is_ul=False, enb_label="enb1")
                send_frame(w, s1ap_paging)
                try:
                    await w.drain()
                except Exception:
                    pass

    async def send_s10_request(
        self,
        req_bytes: bytes,
        msg_name: str,
        seq: int,
        peer_addr: Tuple[str, int],
    ) -> bytes:
        """Send GTPv2-C request over real UDP S10 socket to peer MME and await response."""
        transport = self._s10_transport or self._s11_transport
        if transport is None or self._loop is None:
            raise RuntimeError("MME S10/S11 UDP transport not started")
        fut: asyncio.Future[bytes] = self._loop.create_future()
        self._pending_s10[seq] = fut
        if self.trace_callback:
            ts = self.local_clock.now_ms() if self.local_clock else int(time.time() * 1000)
            self.trace_callback({
                "proto": "gtpv2",
                "src": f"mme{self.mme_id}",
                "dst": "mme_peer",
                "raw_hex": req_bytes.hex(),
                "ts_sim_ms": ts,
                "name": msg_name,
                "l4": {"src": f"{self.ip}:2123", "dst": f"{peer_addr[0]}:2123"},
            })
        transport.sendto(req_bytes, peer_addr)
        try:
            return await asyncio.wait_for(fut, timeout=3.0)
        finally:
            self._pending_s10.pop(seq, None)

    def _send_s10_oneway(
        self,
        msg_bytes: bytes,
        msg_name: str,
        peer_addr: Tuple[str, int],
    ) -> None:
        """Send one-way GTPv2-C S10 message (Context Response / Context Acknowledge) over real UDP."""
        transport = self._s10_transport or self._s11_transport
        if transport is None:
            return
        if self.trace_callback:
            ts = self.local_clock.now_ms() if self.local_clock else int(time.time() * 1000)
            self.trace_callback({
                "proto": "gtpv2",
                "src": f"mme{self.mme_id}",
                "dst": "mme_peer",
                "raw_hex": msg_bytes.hex(),
                "ts_sim_ms": ts,
                "name": msg_name,
                "l4": {"src": f"{self.ip}:2123", "dst": f"{peer_addr[0]}:2123"},
            })
        transport.sendto(msg_bytes, peer_addr)

    def _handle_s10_context_request(self, msg: Dict[str, Any], addr: Tuple[str, int]) -> None:
        """Old MME handler for GTPv2-C S10 Context Request (130) -> Context Response (131) over real UDP."""
        seq = msg["seq"]
        imsi = None
        new_mme_teid = 0
        for ie in msg["ies"]:
            if ie["type"] == IE_IMSI:
                imsi = decode_imsi_ie(ie["val"])
            elif ie["type"] == IE_F_TEID:
                f_info = decode_f_teid_ie(ie["val"])
                new_mme_teid = f_info.get("teid", 0)

        old_mme_teid = 0
        old_ctx = None
        for uid, c in self.ue_contexts.items():
            if imsi and c.get("imsi") == imsi:
                old_mme_teid = uid
                old_ctx = c
                break
        if old_ctx is None and self.ue_contexts:
            old_mme_teid, old_ctx = next(iter(self.ue_contexts.items()))
            imsi = imsi or old_ctx.get("imsi", "001010000000001")

        sgw_s11_teid = old_ctx.get("sgw_s11_teid", 0) if old_ctx else 0
        kasme = (old_ctx.get("kasme") if old_ctx else None) or (b"\xcc" * 32)
        dl_cnt = old_ctx.get("dl_nas_count", 0) if old_ctx else 0
        ul_cnt = old_ctx.get("ul_nas_count", 0) if old_ctx else 0
        cipher_alg = old_ctx.get("selected_cipher_alg", 2) if old_ctx else 2
        integ_alg = old_ctx.get("selected_integ_alg", 2) if old_ctx else 2
        ue_ip = (old_ctx.get("ue_ip") if old_ctx else None) or "10.45.0.2"

        resp_ies = [
            make_cause_ie(CAUSE_REQUEST_ACCEPTED),
            make_imsi_ie(imsi or "001010000000001"),
            make_f_teid_ie(IFACE_S10_MME_GTP_C, old_mme_teid, self.ip),
            make_f_teid_ie(IFACE_S11_SGW_GTP_C, sgw_s11_teid, self.sgw_ip, instance=1),
            make_mm_context_eps_ie(
                kasme=kasme,
                dl_nas_count=dl_cnt,
                ul_nas_count=ul_cnt,
                cipher_alg=cipher_alg,
                integ_alg=integ_alg,
            ),
            make_paa_ie(ue_ip),
        ]
        ctx_resp = build_gtpv2_msg(
            msg_type=MSG_CONTEXT_RESPONSE,
            teid=new_mme_teid,
            seq=seq,
            ies=resp_ies,
        )
        self._send_s10_oneway(ctx_resp, "ContextResponse", addr)

    async def initiate_network_detach(
        self,
        mme_ue_s1ap_id: int,
        detach_type: int = 1,
    ) -> None:
        """Send Network-Initiated Detach Request MT (0x45) over real S1AP TCP to serving eNB."""
        ctx = self.ue_contexts[mme_ue_s1ap_id]
        enb_ue_id = ctx.get("enb_ue_s1ap_id", 1)
        det_mt_plain = build_detach_request_mt(detach_type=detach_type)
        if ctx.get("security_active") and ctx.get("k_nas_int"):
            det_mt_wire = wrap_nas_security(
                plain_nas=det_mt_plain,
                k_nas_int=ctx["k_nas_int"],
                k_nas_enc=ctx["k_nas_enc"],
                count=ctx["dl_nas_count"],
                bearer=0,
                direction=1,
                sec_hdr_type=SEC_HDR_INTEGRITY_CIPHERED,
                cipher_alg=ctx["selected_cipher_alg"],
                integ_alg=ctx["selected_integ_alg"],
            )
            ctx["dl_nas_count"] += 1
        else:
            det_mt_wire = det_mt_plain
        ctx["state"] = "DETACH_REQUEST_SENT"
        self._emit_nas_trace(f"mme{self.mme_id}", f"ue_{ctx.get('imsi', '0')}", "DetachRequestMT", det_mt_wire, det_mt_plain)
        s1ap_pdu = build_downlink_nas_transport(
            mme_ue_s1ap_id=mme_ue_s1ap_id,
            enb_ue_s1ap_id=enb_ue_id,
            nas_pdu=det_mt_wire,
        )
        writer = self._enb_writers.get(mme_ue_s1ap_id)
        if writer is None or writer.is_closing():
            writer = next((w for w in self._s1ap_writers if not w.is_closing()), None)
        if writer is None:
            raise RuntimeError(f"MME#{self.mme_id}: No active S1AP connection to send DetachRequestMT")
        self._emit_s1ap_trace(writer, "DownlinkNASTransport", s1ap_pdu, is_ul=False, enb_label=f"enb{enb_ue_id}")
        send_frame(writer, s1ap_pdu)
        await writer.drain()

    def on_udp_datagram(self, data: bytes, addr: Tuple[str, int]) -> None:
        try:
            msg = parse_gtpv2_msg(data)
        except Exception as e:
            logger.debug(f"MME: Failed to parse UDP GTPv2 packet: {e}")
            return
        mtype = msg["msg_type"]
        if mtype == MSG_DOWNLINK_DATA_NOTIFICATION and self._loop:
            task = self._loop.create_task(self._handle_ddn_async(data, addr))
            self._client_tasks.add(task)
            task.add_done_callback(self._client_tasks.discard)
            return
        if mtype == MSG_CREATE_BEARER_REQUEST and self._loop:
            task = self._loop.create_task(self._handle_create_bearer_req_async(msg, addr))
            self._client_tasks.add(task)
            task.add_done_callback(self._client_tasks.discard)
            return
        if mtype == MSG_DELETE_BEARER_REQUEST and self._loop:
            task = self._loop.create_task(self._handle_delete_bearer_req_async(msg, addr))
            self._client_tasks.add(task)
            task.add_done_callback(self._client_tasks.discard)
            return
        if mtype == MSG_CONTEXT_REQUEST:
            self._handle_s10_context_request(msg, addr)
            return
        if mtype == MSG_CONTEXT_RESPONSE:
            fut = self._pending_s10.pop(msg["seq"], None)
            if fut and not fut.done():
                fut.set_result(data)
            return
        if mtype == MSG_CONTEXT_ACKNOWLEDGE:
            ctx = self.ue_contexts.get(msg["teid"])
            if ctx:
                ctx["state"] = "TRANSFERRED"
                ctx["s10_context_ack_received"] = True
            return
        if mtype == MSG_FORWARD_RELOCATION_REQUEST and self._loop:
            task = self._loop.create_task(self._handle_n26_forward_relocation_req(msg, addr))
            self._client_tasks.add(task)
            task.add_done_callback(self._client_tasks.discard)
            return
        if mtype == MSG_FORWARD_RELOCATION_COMPLETE_ACK:
            return
        fut = self._pending_s11.pop(msg["seq"], None)
        if fut and not fut.done():
            fut.set_result(data)
        return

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
        self._loop = loop
        if self.s11_port == 0:
            self.s11_port = t.get_extra_info("sockname")[1]
        if self.s10_port is not None:
            t10, _ = await loop.create_datagram_endpoint(
                lambda: _MmeUdpProtocol(self),
                local_addr=(self.ip, self.s10_port),
            )
            self._s10_transport = t10
            if self.s10_port == 0:
                self.s10_port = t10.get_extra_info("sockname")[1]

        if self.n26_port is not None:
            t26, _ = await loop.create_datagram_endpoint(
                lambda: _MmeUdpProtocol(self),
                local_addr=(self.ip, self.n26_port),
            )
            self._n26_transport = t26
            if self.n26_port == 0:
                self.n26_port = t26.get_extra_info("sockname")[1]
        self.is_running = True

        logger.info(f"MME#{self.mme_id} started on {self.ip}")



    def process_path_switch_request(

        self,

        new_enb_ue_s1ap_id: int,

        source_mme_ue_s1ap_id: int,

        target_enb_ip: str,

        target_enb_teid: int,

    ) -> Tuple[bytes, bytes, Optional[bytes]]:

        """Handle S1AP PathSwitchRequest for X2 Handover per TS 36.413 §9.1.5.11 & TS 23.401 §5.5.1.1.2.



        Steps:

        1. MME updates UE context with Target eNB endpoint.

        2. MME sends GTPv2-C Modify Bearer Request to SGW to switch downlink GTP-U tunnel.

        3. SGW replies with Modify Bearer Response.

        4. MME replies with S1AP PathSwitchRequestAcknowledge.

        Returns (s1ap_path_switch_ack, gtpv2_modify_req, gtpv2_modify_resp).

        """

        ctx = self.ue_contexts.get(source_mme_ue_s1ap_id)

        if not ctx:

            for c in self.ue_contexts.values():

                if c.get("state") == "ATTACHED":

                    ctx = c

                    break



        mme_ue_id = ctx["mme_ue_s1ap_id"] if ctx else source_mme_ue_s1ap_id

        if ctx:

            ctx["enb_ue_s1ap_id"] = new_enb_ue_s1ap_id

            ctx["enb_s1u_ip"] = target_enb_ip

            ctx["enb_s1u_teid"] = target_enb_teid



        sgw_teid = ctx.get("sgw_s11_teid", 100) if ctx else 100

        mb_b_ctx = make_bearer_context_ie(

            make_ebi_ie(5) + make_f_teid_ie(IFACE_S1_U_ENB_GTP_U, target_enb_teid, target_enb_ip)

        )

        mb_req = build_gtpv2_msg(

            msg_type=MSG_MODIFY_BEARER_REQUEST,

            teid=sgw_teid,

            seq=self._gtp_seq,

            ies=[mb_b_ctx],

        )

        self._gtp_seq += 1



        mb_resp = None

        if self.sgw_node:

            mb_resp = self.sgw_node.handle_s11_message(mb_req, (self.ip, self.s11_port))



        s1ap_ack = build_path_switch_request_ack(

            mme_ue_s1ap_id=mme_ue_id,

            enb_ue_s1ap_id=new_enb_ue_s1ap_id,

            k_enb_star=ctx.get("kasme", b"\xaa" * 32) if ctx else b"\xaa" * 32,

        )

        return s1ap_ack, mb_req, mb_resp



    def process_s1_handover_flow(

        self,

        source_enb_ue_s1ap_id: int,

        mme_ue_s1ap_id: int,

        target_cell_id: int = 2,

        target_enb_ip: str = "127.0.0.30",

        target_enb_teid: int = 2001,

        target_enb_ue_s1ap_id: int = 2,

    ) -> Dict[str, bytes]:

        """Perform S1-based Handover per TS 23.401 §5.5.1.2.2.



        Strict Order per 3GPP Specification:

        1. S1AP HandoverRequired (Source eNB -> MME)

        2. S1AP HandoverRequest (MME -> Target eNB)

        3. S1AP HandoverRequestAcknowledge (Target eNB -> MME)

        4. S1AP HandoverCommand (MME -> Source eNB)

        5. S1AP eNBStatusTransfer (Source eNB -> MME)

        6. S1AP MMEStatusTransfer (MME -> Target eNB)

        7. S1AP HandoverNotify (Target eNB -> MME)

        8. GTPv2-C Modify Bearer Request/Response (MME <-> SGW)

        9. S1AP UEContextReleaseCommand/Complete (MME <-> Source eNB)

        """

        ctx = self.ue_contexts.get(mme_ue_s1ap_id)

        if not ctx:

            for c in self.ue_contexts.values():

                if c.get("state") == "ATTACHED":

                    ctx = c

                    break

        mme_id = ctx["mme_ue_s1ap_id"] if ctx else mme_ue_s1ap_id

        sgw_teid = ctx.get("sgw_s11_teid", 100) if ctx else 100

        kasme = ctx.get("kasme", b"\xaa" * 32) if ctx else b"\xaa" * 32



        # 1. Source eNB -> MME: HandoverRequired

        h_req_src = build_handover_required(

            mme_ue_s1ap_id=mme_id,

            enb_ue_s1ap_id=source_enb_ue_s1ap_id,

            target_cell_id=target_cell_id,

        )



        # 2. MME -> Target eNB: HandoverRequest

        h_req_tgt = build_handover_request(

            mme_ue_s1ap_id=mme_id,

            erab_id=5,

            qci=9,

            sgw_ip="127.0.0.22",

            sgw_teid=1001,

            k_enb_star=kasme,

        )



        # 3. Target eNB -> MME: HandoverRequestAcknowledge

        h_ack_tgt = build_handover_request_ack(

            mme_ue_s1ap_id=mme_id,

            enb_ue_s1ap_id=target_enb_ue_s1ap_id,

            erab_id=5,

            enb_ip=target_enb_ip,

            enb_teid=target_enb_teid,

        )



        # 4. MME -> Source eNB: HandoverCommand

        h_cmd_src = build_handover_command(

            mme_ue_s1ap_id=mme_id,

            enb_ue_s1ap_id=source_enb_ue_s1ap_id,

        )



        # 5. Source eNB -> MME: eNBStatusTransfer

        enb_st = build_enb_status_transfer(

            mme_ue_s1ap_id=mme_id,

            enb_ue_s1ap_id=source_enb_ue_s1ap_id,

            erab_id=5,

        )



        # 6. MME -> Target eNB: MMEStatusTransfer

        mme_st = build_mme_status_transfer(

            mme_ue_s1ap_id=mme_id,

            enb_ue_s1ap_id=target_enb_ue_s1ap_id,

            erab_id=5,

        )



        # 7. Target eNB -> MME: HandoverNotify

        h_not = build_handover_notify(

            mme_ue_s1ap_id=mme_id,

            enb_ue_s1ap_id=target_enb_ue_s1ap_id,

            cell_id=target_cell_id,

        )



        # 8. MME -> SGW: Modify Bearer Request / Response

        mb_b_ctx = make_bearer_context_ie(

            make_ebi_ie(5) + make_f_teid_ie(IFACE_S1_U_ENB_GTP_U, target_enb_teid, target_enb_ip)

        )

        mb_req = build_gtpv2_msg(

            msg_type=MSG_MODIFY_BEARER_REQUEST,

            teid=sgw_teid,

            seq=self._gtp_seq,

            ies=[mb_b_ctx],

        )

        self._gtp_seq += 1

        mb_resp = None

        if self.sgw_node:

            mb_resp = self.sgw_node.handle_s11_message(mb_req, (self.ip, self.s11_port))



        # 9. MME -> Source eNB: UEContextReleaseCommand / Complete

        rel_cmd = build_ue_context_release_command(

            mme_ue_s1ap_id=mme_id,

            enb_ue_s1ap_id=source_enb_ue_s1ap_id,

            cause_group="nas",

            cause_value="normal-release",

        )

        rel_cmp = build_ue_context_release_complete(

            mme_ue_s1ap_id=mme_id,

            enb_ue_s1ap_id=source_enb_ue_s1ap_id,

        )



        # Update context

        if ctx:

            ctx["enb_ue_s1ap_id"] = target_enb_ue_s1ap_id

            ctx["enb_s1u_ip"] = target_enb_ip

            ctx["enb_s1u_teid"] = target_enb_teid



        return {

            "handover_required": h_req_src,

            "handover_request": h_req_tgt,

            "handover_request_ack": h_ack_tgt,

            "handover_command": h_cmd_src,

            "enb_status_transfer": enb_st,

            "mme_status_transfer": mme_st,

            "handover_notify": h_not,

            "modify_bearer_request": mb_req,

            "modify_bearer_response": mb_resp,

            "ue_context_release_command": rel_cmd,

            "ue_context_release_complete": rel_cmp,

        }



    async def stop(self) -> None:

        """Gracefully stop MME servers."""

        self.is_running = False
        for fut in list(self._pending_s11.values()):
            if not fut.done():
                fut.cancel()
        self._pending_s11.clear()
        for fut in list(self._pending_s10.values()):
            if not fut.done():
                fut.cancel()
        self._pending_s10.clear()
        self._enb_writers.clear()
        self._s1ap_writers.clear()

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
        if self._n26_transport:
            self._n26_transport.close()
            self._n26_transport = None
        for fut in list(self._n26_pending_ho.values()):
            if not fut.done():
                fut.cancel()
        self._n26_pending_ho.clear()
        if self._s10_transport:
            self._s10_transport.close()
            self._s10_transport = None
        await asyncio.sleep(0.05)


        logger.info(f"MME#{self.mme_id} stopped")




    def _emit_s1ap_trace(
        self,
        writer: Optional[asyncio.StreamWriter],
        name: str,
        raw: bytes,
        is_ul: bool,
        enb_label: str = "enb1",
    ) -> None:
        if not self.trace_callback:
            return
        ts = self.local_clock.now_ms() if self.local_clock else int(time.time() * 1000)
        enb_ip = "127.0.0.20"
        if writer is not None:
            try:
                peer = writer.get_extra_info("peername")
                if peer and isinstance(peer, tuple) and str(peer[0]).startswith("127.0.0.") and peer[0] != "127.0.0.1":
                    enb_ip = str(peer[0])
            except Exception:
                pass
        src_ip = enb_ip if is_ul else self.ip
        dst_ip = self.ip if is_ul else enb_ip
        self.trace_callback({
            "proto": "s1ap",
            "src": enb_label if is_ul else f"mme{self.mme_id}",
            "dst": f"mme{self.mme_id}" if is_ul else enb_label,
            "raw_hex": raw.hex(),
            "ts_sim_ms": ts,
            "name": name,
            "l4": {"src": f"{src_ip}:36412", "dst": f"{dst_ip}:36412", "ppid": 18},
        })

    async def _handle_s1ap_conn(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        cur_task = asyncio.current_task()
        if cur_task:
            self._client_tasks.add(cur_task)
        self.active_connections.append(writer)
        self._s1ap_writers.append(writer)

        try:

            while self.is_running:

                data = await async_read_frame(reader)

                if not data:

                    break

                pdu_info = decode_s1ap_pdu(data)

                proc_code = pdu_info.get("procedure_code")

                enb_ue_id = pdu_info.get("enb_ue_s1ap_id", 1)

                mme_ue_id = pdu_info.get("mme_ue_s1ap_id")



                if proc_code == PROC_INITIAL_UE_MESSAGE:

                    nas_pdu = pdu_info.get("nas_pdu", b"")

                    mme_ue_id, resp = await self.process_initial_ue_message_async(enb_ue_id, nas_pdu)
                    cell_id = pdu_info.get("cell_id")
                    if cell_id is not None:
                        self._enb_writers_by_cell[cell_id] = writer
                    if mme_ue_id:
                        self._enb_writers[mme_ue_id] = writer
                    if not resp:
                        continue
                    init_resp_name = "InitialContextSetupRequest" if "InitialContext" in decode_s1ap_pdu(resp).get("message_name", "") else "DownlinkNASTransport"

                    self._emit_s1ap_trace(writer, init_resp_name, resp, is_ul=False, enb_label=f"enb{enb_ue_id}")

                    send_frame(writer, resp)

                    await writer.drain()

                elif proc_code == PROC_UPLINK_NAS_TRANSPORT:

                    nas_pdu = pdu_info.get("nas_pdu", b"")

                    resp = await self.process_uplink_nas_transport_async(mme_ue_id, enb_ue_id, nas_pdu)

                    if resp:

                        resp_name = "InitialContextSetupRequest" if "InitialContext" in decode_s1ap_pdu(resp).get("message_name", "") else "DownlinkNASTransport"

                        self._emit_s1ap_trace(writer, resp_name, resp, is_ul=False, enb_label=f"enb{enb_ue_id}")

                        send_frame(writer, resp)

                        await writer.drain()

                elif proc_code == PROC_INITIAL_CONTEXT_SETUP:

                    enb_ip = pdu_info.get("enb_ip", "127.0.0.20")

                    enb_teid = pdu_info.get("enb_teid", 2001)

                    await self.process_initial_context_setup_response_async(mme_ue_id, enb_ue_id, enb_ip, enb_teid)
                elif proc_code == PROC_UE_CONTEXT_RELEASE_REQUEST:
                    s1ap_cmd = await self.process_ue_context_release_request_async(mme_ue_id, enb_ue_id)
                    self._emit_s1ap_trace(writer, "UEContextReleaseCommand", s1ap_cmd, is_ul=False, enb_label=f"enb{enb_ue_id}")
                    send_frame(writer, s1ap_cmd)
                    await writer.drain()
                elif proc_code == PROC_UE_CONTEXT_RELEASE:
                    self.process_ue_context_release_complete(mme_ue_id, enb_ue_id)
                elif proc_code == PROC_PATH_SWITCH_REQUEST:
                    enb_ip = pdu_info.get("enb_ip", "127.0.0.30")
                    enb_teid = pdu_info.get("enb_teid", 3001)
                    target_enb_ue_id = enb_ue_id
                    source_mme_ue_id = pdu_info.get("source_mme_ue_s1ap_id") or pdu_info.get("mme_ue_s1ap_id") or mme_ue_id
                    ctx = self.ue_contexts.get(source_mme_ue_id, {})
                    b_ctx = make_bearer_context_ie(
                        make_ebi_ie(ctx.get("default_bearer_id", 5) or 5)
                        + make_f_teid_ie(IFACE_S1_U_ENB_GTP_U, enb_teid, enb_ip)
                    )
                    mb_seq = self._next_gtp_seq()
                    mb_req = build_gtpv2_msg(
                        msg_type=MSG_MODIFY_BEARER_REQUEST,
                        teid=ctx.get("sgw_s11_teid", 100),
                        seq=mb_seq,
                        ies=[b_ctx],
                    )
                    await self.send_s11_request(mb_req, "ModifyBearerRequest", mb_seq)
                    ctx["enb_s1u_ip"] = enb_ip
                    ctx["enb_s1u_teid"] = enb_teid
                    ctx["enb_ue_s1ap_id"] = target_enb_ue_id
                    self._enb_writers[source_mme_ue_id] = writer
                    psw_ack = build_path_switch_request_ack(
                        mme_ue_s1ap_id=source_mme_ue_id,
                        enb_ue_s1ap_id=target_enb_ue_id,
                        erab_id=ctx.get("default_bearer_id", 5) or 5,
                    )
                    self._emit_s1ap_trace(writer, "PathSwitchRequestAcknowledge", psw_ack, is_ul=False, enb_label=f"enb{target_enb_ue_id}")
                    send_frame(writer, psw_ack)
                    await writer.drain()
                elif proc_code == PROC_HANDOVER_PREPARATION:
                    target_cell_id = pdu_info.get("target_cell_id", 2)
                    ctx = self.ue_contexts.get(mme_ue_id, {})
                    ctx["source_enb_ue_s1ap_id"] = enb_ue_id
                    ctx["source_writer"] = writer
                    ctx["target_cell_id"] = target_cell_id
                    target_writer = self._enb_writers_by_cell.get(target_cell_id)
                    if not target_writer:
                        for w in self._s1ap_writers:
                            if w != writer:
                                target_writer = w
                                break
                    ctx["target_writer"] = target_writer
                    h_req = build_handover_request(
                        mme_ue_s1ap_id=mme_ue_id,
                        erab_id=ctx.get("default_bearer_id", 5) or 5,
                        qci=9,
                        sgw_ip=ctx.get("sgw_s1u_ip", "127.0.0.22"),
                        sgw_teid=ctx.get("sgw_s1u_teid", 1001),
                    )
                    self._emit_s1ap_trace(target_writer, "HandoverRequest", h_req, is_ul=False, enb_label=f"enb{target_cell_id}")
                    if target_writer:
                        send_frame(target_writer, h_req)
                        await target_writer.drain()
                elif proc_code == PROC_HANDOVER_RESOURCE_ALLOCATION:
                    ctx = self.ue_contexts.get(mme_ue_id, {})
                    ctx["target_enb_ue_s1ap_id"] = enb_ue_id
                    ctx["target_enb_ip"] = pdu_info.get("enb_ip", "127.0.0.30")
                    ctx["target_enb_teid"] = pdu_info.get("enb_teid", 3001)
                    if mme_ue_id in self._n26_pending_ho:
                        fut = self._n26_pending_ho.pop(mme_ue_id)
                        if not fut.done():
                            fut.set_result({
                                "enb_ip": ctx["target_enb_ip"],
                                "enb_teid": ctx["target_enb_teid"],
                                "target_enb_ue_id": enb_ue_id,
                                "target_to_source_container": pdu_info.get("target_to_source_container", b""),
                            })
                        continue
                    source_writer = ctx.get("source_writer")
                    source_enb_ue_id = ctx.get("source_enb_ue_s1ap_id", 1)
                    h_cmd = build_handover_command(
                        mme_ue_s1ap_id=mme_ue_id,
                        enb_ue_s1ap_id=source_enb_ue_id,
                    )
                    self._emit_s1ap_trace(source_writer, "HandoverCommand", h_cmd, is_ul=False, enb_label=f"enb{source_enb_ue_id}")
                    if source_writer:
                        send_frame(source_writer, h_cmd)
                        await source_writer.drain()
                elif proc_code == PROC_ENB_STATUS_TRANSFER:
                    ctx = self.ue_contexts.get(mme_ue_id, {})
                    target_writer = ctx.get("target_writer")
                    target_enb_ue_id = ctx.get("target_enb_ue_s1ap_id", 2)
                    mme_st = build_mme_status_transfer(
                        mme_ue_s1ap_id=mme_ue_id,
                        enb_ue_s1ap_id=target_enb_ue_id,
                        erab_id=ctx.get("default_bearer_id", 5) or 5,
                    )
                    self._emit_s1ap_trace(target_writer, "MMEStatusTransfer", mme_st, is_ul=False, enb_label=f"enb{target_enb_ue_id}")
                    if target_writer:
                        send_frame(target_writer, mme_st)
                        await target_writer.drain()
                elif proc_code == PROC_HANDOVER_NOTIFICATION:
                    ctx = self.ue_contexts.get(mme_ue_id, {})
                    target_enb_ip = ctx.get("target_enb_ip", "127.0.0.30")
                    target_enb_teid = ctx.get("target_enb_teid", 3001)
                    b_ctx = make_bearer_context_ie(
                        make_ebi_ie(ctx.get("default_bearer_id", 5) or 5)
                        + make_f_teid_ie(IFACE_S1_U_ENB_GTP_U, target_enb_teid, target_enb_ip)
                    )
                    mb_seq = self._next_gtp_seq()
                    mb_req = build_gtpv2_msg(
                        msg_type=MSG_MODIFY_BEARER_REQUEST,
                        teid=ctx.get("sgw_s11_teid", 100),
                        seq=mb_seq,
                        ies=[b_ctx],
                    )
                    await self.send_s11_request(mb_req, "ModifyBearerRequest", mb_seq)
                    ctx["enb_s1u_ip"] = target_enb_ip
                    ctx["enb_s1u_teid"] = target_enb_teid
                    ctx["enb_ue_s1ap_id"] = enb_ue_id
                    self._enb_writers[mme_ue_id] = writer
                    source_writer = ctx.get("source_writer")
                    source_enb_ue_id = ctx.get("source_enb_ue_s1ap_id", 1)
                    if source_writer:
                        rel_cmd = build_ue_context_release_command(
                            mme_ue_s1ap_id=mme_ue_id,
                            enb_ue_s1ap_id=source_enb_ue_id,
                            cause_group="radioNetwork",
                            cause_value="successful-handover",
                        )
                        self._emit_s1ap_trace(source_writer, "UEContextReleaseCommand", rel_cmd, is_ul=False, enb_label=f"enb{source_enb_ue_id}")
                        send_frame(source_writer, rel_cmd)
                        await source_writer.drain()
                    amf_n26_addr = ctx.get("amf_n26_addr")
                    if amf_n26_addr and self._n26_transport:
                        c_seq = self._next_gtp_seq()
                        c_notif = build_gtpv2_msg(
                            msg_type=MSG_FORWARD_RELOCATION_COMPLETE_NOTIFICATION,
                            teid=ctx.get("amf_n26_teid", 1),
                            seq=c_seq,
                            ies=[],
                        )
                        if self.trace_callback:
                            ts = self.local_clock.now_ms() if self.local_clock else int(time.time() * 1000)
                            self.trace_callback({
                                "proto": "gtpv2",
                                "src": "MME",
                                "dst": "AMF",
                                "name": "ForwardRelocationCompleteNotification",
                                "raw_hex": c_notif.hex(),
                                "ts_sim_ms": ts,
                                "l4": {"src": f"{self.ip}:{self.n26_port}", "dst": f"{amf_n26_addr[0]}:{amf_n26_addr[1]}"},
                            })
                        self._n26_transport.sendto(c_notif, amf_n26_addr)

                elif proc_code == PROC_E_RAB_SETUP:
                    ctx = self.ue_contexts.get(mme_ue_id, {})
                    seq = ctx.get("pending_create_bearer_seq", 100)
                    sgw_teid = ctx.get("sgw_s11_teid", 100)
                    cb_res = build_create_bearer_response(
                        sgw_s11_teid=sgw_teid,
                        seq=seq,
                        ebi=6,
                        enb_s1u_ip=pdu_info.get("enb_ip", "127.0.0.20"),
                        enb_s1u_teid=pdu_info.get("enb_teid", 2002),
                    )
                    if self.trace_callback:
                        ts = self.local_clock.now_ms() if self.local_clock else int(time.time() * 1000)
                        self.trace_callback({
                            "proto": "gtpv2",
                            "src": f"mme{self.mme_id}",
                            "dst": "sgw",
                            "raw_hex": cb_res.hex(),
                            "ts_sim_ms": ts,
                            "name": "CreateBearerResponse",
                            "l4": {"src": f"{self.ip}:2123", "dst": f"{self.sgw_ip}:2123"},
                        })
                    if self._s11_transport:
                        sgw_addr = ctx.get("pending_create_bearer_addr", (self.sgw_ip, self.sgw_s11_port))
                        self._s11_transport.sendto(cb_res, sgw_addr)
                elif proc_code == PROC_E_RAB_RELEASE:
                    ctx = self.ue_contexts.get(mme_ue_id, {})
                    if "bearers" in ctx and 6 in ctx["bearers"]:
                        ctx["bearers"].pop(6, None)
                    seq = ctx.get("pending_delete_bearer_seq", 101)
                    sgw_teid = ctx.get("sgw_s11_teid", 100)
                    db_res = build_delete_bearer_response(
                        sgw_s11_teid=sgw_teid,
                        seq=seq,
                        ebi=6,
                    )
                    if self.trace_callback:
                        ts = self.local_clock.now_ms() if self.local_clock else int(time.time() * 1000)
                        self.trace_callback({
                            "proto": "gtpv2",
                            "src": f"mme{self.mme_id}",
                            "dst": "sgw",
                            "raw_hex": db_res.hex(),
                            "ts_sim_ms": ts,
                            "name": "DeleteBearerResponse",
                            "l4": {"src": f"{self.ip}:2123", "dst": f"{self.sgw_ip}:2123"},
                        })
                    if self._s11_transport:
                        sgw_addr = ctx.get("pending_delete_bearer_addr", (self.sgw_ip, self.sgw_s11_port))
                        self._s11_transport.sendto(db_res, sgw_addr)
                elif proc_code == 50:
                    ctx = self.ue_contexts.get(mme_ue_id, {})
                    ies_map = pdu_info.get("ies", {})
                    bearer_list = ies_map.get(199, [])
                    target_ip = "127.0.0.2"
                    target_teid = 5001
                    erab_id = 5
                    if bearer_list and len(bearer_list) > 0:
                        first_item = bearer_list[0].get("value", (None, {}))[1]
                        erab_id = first_item.get("e-RAB-ID", 5)
                        tla = first_item.get("transportLayerAddress", (0, 32))[0]
                        target_ip = f"{(tla >> 24) & 0xFF}.{(tla >> 16) & 0xFF}.{(tla >> 8) & 0xFF}.{tla & 0xFF}"
                        dl_teid_raw = first_item.get("dL-GTP-TEID", (5001).to_bytes(4, "big"))
                        target_teid = int.from_bytes(dl_teid_raw, "big")

                    # Forward DL path update to SGW via GTPv2 Modify Bearer Request
                    b_ctx = make_bearer_context_ie(
                        [make_ebi_ie(erab_id), make_f_teid_ie(IFACE_S1_U_ENB_GTP_U, target_teid, target_ip)]
                    )
                    mb_seq = self._next_gtp_seq()
                    mb_req = build_gtpv2_msg(
                        msg_type=MSG_MODIFY_BEARER_REQUEST,
                        teid=ctx.get("sgw_s11_teid", 100),
                        seq=mb_seq,
                        ies=[b_ctx],
                    )
                    await self.send_s11_request(mb_req, "ModifyBearerRequest", mb_seq)

                    # Reply S1AP E-RABModificationConfirm to MeNB
                    conf = build_e_rab_modification_confirm(
                        mme_ue_s1ap_id=mme_ue_id,
                        enb_ue_s1ap_id=enb_ue_id,
                        erab_id=erab_id,
                    )
                    self._emit_s1ap_trace(writer, "E-RABModificationConfirm", conf, is_ul=False, enb_label=f"enb{enb_ue_id}")
                    send_frame(writer, conf)
                    await writer.drain()
        except Exception as e:

            logger.debug(f"MME S1AP conn error: {e}")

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
            if writer in self._s1ap_writers:
                self._s1ap_writers.remove(writer)



    async def _handle_s6a_conn(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        cur_task = asyncio.current_task()
        if cur_task:
            self._client_tasks.add(cur_task)
        self.active_connections.append(writer)

        try:

            while self.is_running:

                data = await async_read_frame(reader)

                if not data:

                    break

        except Exception:

            pass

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
            if writer in self._s1ap_writers:
                self._s1ap_writers.remove(writer)



    async def _handle_create_bearer_req_async(self, msg: Dict[str, Any], addr: Tuple[str, int]) -> None:
        mme_ue_id = msg.get("teid", 1)
        ctx = self.ue_contexts.get(mme_ue_id)
        if not ctx and self.ue_contexts:
            mme_ue_id, ctx = next(iter(self.ue_contexts.items()))
        if not ctx:
            return
        enb_ue_id = ctx.get("enb_ue_s1ap_id", 1)
        ctx["pending_create_bearer_seq"] = msg.get("seq", 100)
        ctx["pending_create_bearer_addr"] = addr

        s1_setup_req = self.handle_create_bearer_request(mme_ue_id, enb_ue_id, ebi=6, qci=1)
        writer = self._enb_writers.get(mme_ue_id)
        if writer:
            self._emit_s1ap_trace(writer, "E-RABSetupRequest", s1_setup_req, is_ul=False, enb_label=f"enb{enb_ue_id}")
            send_frame(writer, s1_setup_req)
            await writer.drain()

    async def _handle_delete_bearer_req_async(self, msg: Dict[str, Any], addr: Tuple[str, int]) -> None:
        mme_ue_id = msg.get("teid", 1)
        ctx = self.ue_contexts.get(mme_ue_id)
        if not ctx and self.ue_contexts:
            mme_ue_id, ctx = next(iter(self.ue_contexts.items()))
        if not ctx:
            return
        enb_ue_id = ctx.get("enb_ue_s1ap_id", 1)
        ctx["pending_delete_bearer_seq"] = msg.get("seq", 101)
        ctx["pending_delete_bearer_addr"] = addr

        rel_cmd = self.handle_release_dedicated_bearer(mme_ue_id, enb_ue_id, erab_id=6)
        writer = self._enb_writers.get(mme_ue_id)
        if writer:
            self._emit_s1ap_trace(writer, "E-RABReleaseCommand", rel_cmd, is_ul=False, enb_label=f"enb{enb_ue_id}")
            try:
                send_frame(writer, rel_cmd)
                await writer.drain()
            except Exception:
                pass

    def handle_create_bearer_request(

        self,

        mme_ue_s1ap_id: int,

        enb_ue_s1ap_id: int,

        ebi: int = 6,

        qci: int = 1,

        sgw_ip: str = "127.0.0.22",

        sgw_teid: int = 1002,

    ) -> bytes:

        """Handle GTPv2 Create Bearer Request and build S1AP E-RABSetupRequest."""

        ctx = self.ue_contexts.get(mme_ue_s1ap_id)

        if ctx:

            if "bearers" not in ctx:

                ctx["bearers"] = {}

            ctx["bearers"][ebi] = {

                "ebi": ebi,

                "qci": qci,

                "sgw_s1u_ip": sgw_ip,

                "sgw_s1u_teid": sgw_teid,

                "state": "SETUP_PENDING",

            }

        return build_e_rab_setup_request(

            mme_ue_s1ap_id=mme_ue_s1ap_id,

            enb_ue_s1ap_id=enb_ue_s1ap_id,

            erab_id=ebi,

            qci=qci,

            sgw_ip=sgw_ip,

            sgw_teid=sgw_teid,

        )



    def handle_e_rab_setup_response(

        self,

        mme_ue_s1ap_id: int,

        erab_id: int = 6,

        enb_ip: str = "127.0.0.20",

        enb_teid: int = 2002,

    ) -> bytes:

        """Handle S1AP E-RABSetupResponse and build GTPv2 Create Bearer Response."""

        ctx = self.ue_contexts.get(mme_ue_s1ap_id)

        sgw_teid = 100

        if ctx:

            if "bearers" not in ctx:

                ctx["bearers"] = {}

            if erab_id not in ctx["bearers"]:

                ctx["bearers"][erab_id] = {"ebi": erab_id}

            ctx["bearers"][erab_id]["enb_s1u_ip"] = enb_ip

            ctx["bearers"][erab_id]["enb_s1u_teid"] = enb_teid

            ctx["bearers"][erab_id]["state"] = "ACTIVE"

            sgw_teid = ctx.get("sgw_s11_teid", 100)



        return build_create_bearer_response(

            sgw_s11_teid=sgw_teid,

            seq=1,

            ebi=erab_id,

            enb_s1u_ip=enb_ip,

            enb_s1u_teid=enb_teid,

        )



    def handle_release_dedicated_bearer(

        self,

        mme_ue_s1ap_id: int,

        enb_ue_s1ap_id: int,

        erab_id: int = 6,

        cause_group: str = "nas",

        cause_value: str = "normal-release",

    ) -> bytes:

        """Build S1AP E-RABReleaseCommand to tear down dedicated bearer."""

        return build_e_rab_release_command(

            mme_ue_s1ap_id=mme_ue_s1ap_id,

            enb_ue_s1ap_id=enb_ue_s1ap_id,

            erab_id=erab_id,

            cause_group=cause_group,

            cause_value=cause_value,

        )



    def handle_e_rab_release_response(

        self,

        mme_ue_s1ap_id: int,

        erab_id: int = 6,

    ) -> bytes:

        """Handle S1AP E-RABReleaseResponse and build GTPv2 Delete Bearer Response."""

        ctx = self.ue_contexts.get(mme_ue_s1ap_id)

        sgw_teid = 100

        if ctx:

            if "bearers" in ctx and erab_id in ctx["bearers"]:

                ctx["bearers"].pop(erab_id, None)

            sgw_teid = ctx.get("sgw_s11_teid", 100)



        return build_delete_bearer_response(

            sgw_s11_teid=sgw_teid,

            seq=2,

            ebi=erab_id,

        )

    async def _handle_n26_forward_relocation_req(
        self,
        msg: Dict[str, Any],
        addr: Tuple[str, int],
    ) -> None:
        """Handle real UDP GTPv2-C Forward Relocation Request (type 133) on N26."""
        try:
            imsi = "001010000000001"
            amf_n26_teid = 1
            kasme_prime = b"\x00" * 32
            dl_nas_count = 0
            ul_nas_count = 0
            target_pci = next(iter(self._enb_writers_by_cell.keys()), 2)
            req_ue_ip: Optional[str] = None
            for ie in msg.get("ies", []):
                itype = ie["type"]
                if itype == IE_IMSI:
                    imsi = decode_imsi_ie(ie["val"])
                elif itype == IE_F_TEID:
                    fi = decode_f_teid_ie(ie["val"])
                    amf_n26_teid = fi.get("teid", amf_n26_teid)
                elif itype == IE_MM_CONTEXT:
                    mm = decode_mm_context_eps_ie(ie["val"])
                    kasme_prime = mm.get("kasme", kasme_prime)
                    dl_nas_count = mm.get("dl_nas_count", 0)
                    ul_nas_count = mm.get("ul_nas_count", 0)
                elif itype == IE_F_CONTAINER:
                    fc = decode_f_container_ie(ie["val"])
                    if fc["data"]:
                        try:
                            target_pci = int.from_bytes(fc["data"][:2], "big")
                        except Exception:
                            pass
                elif itype == IE_PAA and len(ie["val"]) >= 5:
                    req_ue_ip = decode_paa_ie(ie["val"])

            mme_ue_id = self._next_mme_ue_id
            self._next_mme_ue_id += 1

            sgw_s11_teid = 100
            sgw_s1u_ip = self.sgw_ip or "127.0.0.22"
            sgw_s1u_teid = 1001
            ue_ip = req_ue_ip or "10.45.0.2"
            if self._s11_transport and self.sgw_ip:
                try:
                    cs_seq = self._next_gtp_seq()
                    cs_req = build_gtpv2_msg(
                        msg_type=MSG_CREATE_SESSION_REQUEST,
                        teid=0,
                        seq=cs_seq,
                        ies=[
                            make_imsi_ie(imsi),
                            make_f_teid_ie(IFACE_S11_MME_GTP_C, mme_ue_id, self.ip),
                            make_bearer_context_ie(make_ebi_ie(5)),
                        ],
                    )
                    cs_resp_bytes = await self.send_s11_request(cs_req, "CreateSessionRequest", cs_seq)
                    cs_msg = parse_gtpv2_msg(cs_resp_bytes)
                    for ie in cs_msg.get("ies", []):
                        if ie["type"] == IE_F_TEID:
                            fi = decode_f_teid_ie(ie["val"])
                            sgw_s11_teid = fi.get("teid", sgw_s11_teid)
                        elif ie["type"] == IE_PAA and len(ie["val"]) >= 5:
                            ue_ip = decode_paa_ie(ie["val"])
                        elif ie["type"] == IE_BEARER_CONTEXT:
                            b_val = ie["val"]
                            idx = 0
                            while idx + 4 <= len(b_val):
                                t = b_val[idx]
                                l = struct.unpack(">H", b_val[idx + 1 : idx + 3])[0]
                                v = b_val[idx + 4 : idx + 4 + l]
                                if t == IE_F_TEID:
                                    fi = decode_f_teid_ie(v)
                                    sgw_s1u_teid = fi.get("teid", sgw_s1u_teid)
                                idx += 4 + l
                except Exception as exc:
                    logger.debug(f"MME N26 SGW CreateSession note: {exc}")

            k_nas_enc = derive_k_nas_enc_eps(kasme_prime, 2)
            k_nas_int = derive_k_nas_int_eps(kasme_prime, 2)
            k_enb = derive_k_enb(kasme_prime, nas_count=0)

            ctx = {
                "imsi": imsi,
                "mme_ue_s1ap_id": mme_ue_id,
                "default_bearer_id": 5,
                "bearers": {5: {"qci": 9}},
                "state": "HANDOVER_IN_PROGRESS",
                "is_interrat": True,
                "kasme": kasme_prime,
                "k_nas_enc": k_nas_enc,
                "k_nas_int": k_nas_int,
                "dl_nas_count": dl_nas_count,
                "ul_nas_count": ul_nas_count,
                "selected_cipher_alg": 2,
                "selected_integ_alg": 2,
                "security_active": True,
                "sgw_s11_teid": sgw_s11_teid,
                "sgw_s1u_ip": sgw_s1u_ip,
                "sgw_s1u_teid": sgw_s1u_teid,
                "allocated_ip": ue_ip,
                "amf_n26_addr": addr,
                "amf_n26_teid": amf_n26_teid,
            }
            self.ue_contexts[mme_ue_id] = ctx

            target_writer = self._enb_writers_by_cell.get(target_pci)
            if not target_writer and self._s1ap_writers:
                target_writer = self._s1ap_writers[-1]
            ctx["target_writer"] = target_writer
            if target_writer:
                self._enb_writers[mme_ue_id] = target_writer

            fut = self._loop.create_future() if self._loop else asyncio.get_running_loop().create_future()
            self._n26_pending_ho[mme_ue_id] = fut

            h_req = build_handover_request(
                mme_ue_s1ap_id=mme_ue_id,
                erab_id=5,
                qci=9,
                sgw_ip=sgw_s1u_ip,
                sgw_teid=sgw_s1u_teid,
                k_enb_star=k_enb,
            )
            self._emit_s1ap_trace(target_writer, "HandoverRequest", h_req, is_ul=False, enb_label=f"enb{target_pci}")
            if target_writer:
                send_frame(target_writer, h_req)
                await target_writer.drain()

            ho_res = await asyncio.wait_for(fut, timeout=10.0)
            t_to_s_raw = ho_res.get("target_to_source_container", b"")
            lte_rrc_bytes = b""
            if t_to_s_raw:
                try:
                    from pycrate_asn1dir import LTE as _LTE
                    _c = _LTE.S1AP_IEs.TargeteNB_ToSourceeNB_TransparentContainer
                    _c.from_aper(t_to_s_raw)
                    lte_rrc_bytes = bytes(_c.get_val().get("rRC-Container", b""))
                except Exception:
                    try:
                        from emu5g.epc.s1ap import s1ap as _s1ap, _ASN1_LOCK
                        with _ASN1_LOCK:
                            _c = _s1ap.S1AP_IEs.TargeteNB_ToSourceeNB_TransparentContainer
                            _c.from_aper(t_to_s_raw)
                            lte_rrc_bytes = bytes(_c.get_val().get("rRC-Container", b""))
                    except Exception:
                        lte_rrc_bytes = t_to_s_raw
            if not lte_rrc_bytes:
                from emu5g.epc.rrc import build_rrc_connection_reconfiguration_mobility
                lte_rrc_bytes = build_rrc_connection_reconfiguration_mobility(
                    rrc_transaction_identifier=1,
                    target_phys_cell_id=target_pci,
                    c_rnti=0x4321,
                )

            resp_bytes = build_gtpv2_msg(
                msg_type=MSG_FORWARD_RELOCATION_RESPONSE,
                teid=amf_n26_teid,
                seq=msg["seq"],
                ies=[
                    make_cause_ie(CAUSE_REQUEST_ACCEPTED),
                    make_f_teid_ie(IFACE_S10_S3_N26, mme_ue_id, self.ip),
                    make_f_container_ie(3, lte_rrc_bytes),
                ],
            )
            if self.trace_callback:
                ts = self.local_clock.now_ms() if self.local_clock else int(time.time() * 1000)
                self.trace_callback({
                    "proto": "gtpv2",
                    "src": "MME",
                    "dst": "AMF",
                    "name": "ForwardRelocationResponse",
                    "raw_hex": resp_bytes.hex(),
                    "ts_sim_ms": ts,
                    "l4": {"src": f"{self.ip}:{self.n26_port}", "dst": f"{addr[0]}:{addr[1]}"},
                })
            if self._n26_transport:
                self._n26_transport.sendto(resp_bytes, addr)
        except Exception as e:
            logger.error(f"MME N26 Forward Relocation Request error: {e}")

