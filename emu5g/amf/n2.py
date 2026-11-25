"""AMF N2 (NGAP) server implementation (Task T2.1 per TS 38.413).

Binds TCP on 127.0.0.5:38412 with 4-byte length prefix framing.
Encapsulates NGAP APER PDUs, handles:
- NGSetupRequest -> NGSetupResponse / NGSetupFailure
- InitialUEMessage -> registers UE context, allocates AMF-UE-NGAP-ID
- UplinkNASTransport -> verifies context, delivers NAS
- DownlinkNASTransport -> transmits DL NAS to gNB
- ErrorIndication -> defensive protocol error handling
"""

import asyncio
import json
import logging
from typing import Any, Callable, Dict, List, Optional, Set, Tuple
import uuid

from emu5g.amf.auth import AmfAuthController
from emu5g.amf.registration import AmfRegistrationController
from emu5g.amf.ue_ctx import AmfUeContext
from emu5g.common.framing import async_read_frame, send_frame
from emu5g.common.ids import IdAllocator
from emu5g.common.trace import make_trace_event
from emu5g.crypto.kdf import derive_k_asme_prime, derive_k_gnb, derive_nh
from emu5g.epc.gtpv2 import (
    CAUSE_REQUEST_ACCEPTED,
    IE_F_CONTAINER,
    IE_F_TEID,
    IFACE_S10_S3_N26,
    MSG_FORWARD_RELOCATION_COMPLETE_ACK,
    MSG_FORWARD_RELOCATION_COMPLETE_NOTIFICATION,
    MSG_FORWARD_RELOCATION_REQUEST,
    MSG_FORWARD_RELOCATION_RESPONSE,
    build_gtpv2_msg,
    decode_f_container_ie,
    decode_f_teid_ie,
    make_bearer_context_ie,
    make_cause_ie,
    make_ebi_ie,
    make_f_container_ie,
    make_f_teid_ie,
    make_imsi_ie,
    make_mm_context_eps_ie,
    parse_gtpv2_msg,
)
from emu5g.nas.fgmm import decode_registration_request
from emu5g.nas.security import (
    NAS_DIR_UPLINK,
    SEC_HDR_INTEGRITY,
    SEC_HDR_INTEGRITY_CIPHERED,
    SEC_HDR_INTEGRITY_CIPHERED_NEW_CTX,
    is_plain_nas_allowed,
)
from emu5g.ngap.codec import (
    nas_security_capabilities_to_ngap,
    decode_ngap_pdu,
    encode_downlink_nas_transport,
    encode_error_indication,
    encode_path_switch_request_ack,
    decode_path_switch_request,
    encode_initial_context_setup_request,
    encode_ng_setup_failure,
    encode_ng_setup_response,
    encode_ue_context_release_command,
    encode_handover_command,
    decode_handover_required,
    encode_handover_request,
    decode_handover_request_ack,
    decode_handover_notify,
    build_target_to_source_container,
    plmn_to_bytes,
)

logger = logging.getLogger(__name__)

AMF_DEFAULT_IP = "127.0.0.5"
AMF_DEFAULT_PORT = 38412
MAX_FRAME_SIZE = 1024 * 1024  # 1 MiB defensive limit per PLAN §1.5


class AmfN2Server:
    """AMF N2 interface TCP server."""

    def __init__(
        self,
        ip: str = AMF_DEFAULT_IP,
        port: int = AMF_DEFAULT_PORT,
        allowed_gnb_ips: Optional[Set[str]] = None,
        supported_mcc: str = "001",
        supported_mnc: str = "01",
        supported_tac: bytes = b"\x00\x00\x01",
        amf_name: str = "amf1",
        clock: Optional[Any] = None,
        run_id: Optional[str] = None,
        trace_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
        auth: Optional[Any] = None,
        ausf_url: str = "http://127.0.0.8:80",
        secondary_ausf_url: Optional[str] = None,
        auto_smc: bool = True,
        auto_ics: bool = True,
        auto_accept: bool = False,
        sbi_real_timeout_s: float = 30.0,
        mme_n26_ip: Optional[str] = None,
        mme_n26_port: Optional[int] = None,
    ):
        self.ip = ip
        self.port = port
        self.allowed_gnb_ips = allowed_gnb_ips or {"127.0.0.2", "127.0.0.3"}
        self.supported_mcc = supported_mcc
        self.supported_mnc = supported_mnc
        if isinstance(supported_tac, (list, tuple, set)):
            self.supported_tacs = set(supported_tac)
            self.supported_tac = list(supported_tac)[0] if supported_tac else b"\x00\x00\x01"
        else:
            self.supported_tac = supported_tac
            self.supported_tacs = {supported_tac}
        self.gnb_tacs: Dict[int, bytes] = {}
        self.amf_name = amf_name
        self.clock = clock
        self.run_id = run_id or str(uuid.uuid4())
        self.trace_callback = trace_callback
        self.auto_smc = auto_smc
        self.auto_ics = auto_ics
        self.auto_accept = auto_accept
        self.sbi_real_timeout_s = sbi_real_timeout_s
        self.mme_n26_ip = mme_n26_ip
        self.mme_n26_port = mme_n26_port
        self.target_gnb_handler: Optional[Callable[[bytes], bytes]] = None
        self.source_gnb_handler: Optional[Callable[[bytes], bytes]] = None
        self.target_dl_ip: str = "127.0.0.3"
        self.upf_ip: str = "127.0.0.10"
        self.upf_teid: bytes = b"\x00\x00\x00\x01"
        self.registration_controller = AmfRegistrationController(clock=clock, trace_callback=trace_callback)
        self.registration_controller.retransmit_callback = self._on_retransmit_registration_accept
        self.pdu_controller: Optional[Any] = None
        self.auth = auth or AmfAuthController(
            clock=clock,
            run_id=self.run_id,
            ausf_url=ausf_url,
            secondary_ausf_url=secondary_ausf_url,
            trace_callback=trace_callback,
            sbi_real_timeout_s=sbi_real_timeout_s,
        )
        self.registration_controller.auth_controller = self.auth

        self.server: Optional[asyncio.Server] = None
        self.id_allocator = IdAllocator("amf_ue_ngap_id", start=1, max_val=(1 << 40) - 1)
        self.ue_contexts: Dict[int, AmfUeContext] = {}  # amf_ue_ngap_id -> context
        self.ran_to_amf_map: Dict[Tuple[int, int], int] = {}  # (gnb_id, ran_ue_id) -> amf_ue_id

        # Connected gNodeB sessions: gnb_id -> writer
        self.gnb_sessions: Dict[int, asyncio.StreamWriter] = {}
        self.active_connections: List[asyncio.StreamWriter] = []
        self._client_tasks: Set[asyncio.Task] = set()
        self._running = False
        self._n26_transport: Optional[asyncio.DatagramTransport] = None
        self.n26_port: int = 0
        self._n26_gtp_seq: int = 1
        self._pending_n26_reqs: Dict[int, asyncio.Future[bytes]] = {}
        self._n26_teid_to_amf: Dict[int, Tuple[int, int, int]] = {}

    async def start(self) -> None:
        """Start listening on N2 TCP socket."""
        self._running = True
        self._loop = asyncio.get_running_loop()
        if hasattr(self.auth, "_loop"):
            self.auth._loop = self._loop
        last_err: Optional[Exception] = None
        for _ in range(10):
            try:
                self.server = await asyncio.start_server(self._handle_client, self.ip, self.port)
                last_err = None
                break
            except OSError as exc:
                last_err = exc
                await asyncio.sleep(0.05)
        if last_err is not None:
            raise last_err
        logger.info(f"AMF N2 server listening on {self.ip}:{self.port}")

    async def stop(self) -> None:
        """Stop N2 server and close active connections."""
        self._running = False
        for ctx in list(self.ue_contexts.values()):
            if hasattr(self.auth, "_cancel_t3560"):
                self.auth._cancel_t3560(ctx)
        for t in list(self._client_tasks):
            if not t.done():
                t.cancel()
        if self._client_tasks:
            await asyncio.gather(*self._client_tasks, return_exceptions=True)
            self._client_tasks.clear()
        if self.server:
            self.server.close()
            try:
                await asyncio.wait_for(self.server.wait_closed(), timeout=1.0)
            except Exception:
                pass
        for w in list(self.active_connections):
            try:
                w.close()
                await asyncio.wait_for(w.wait_closed(), timeout=0.5)
            except Exception:
                pass
        self.active_connections.clear()
        if self._n26_transport:
            self._n26_transport.close()
            self._n26_transport = None
        for fut in list(self._pending_n26_reqs.values()):
            if not fut.done():
                fut.cancel()
        self._pending_n26_reqs.clear()
        self.gnb_sessions.clear()
        await asyncio.sleep(0.05)
        logger.info("AMF N2 server stopped")

    async def _handle_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        """Handle incoming N2 connection from gNB."""
        peername = writer.get_extra_info("peername")
        client_ip = peername[0] if peername else "unknown"

        # Security check: only allowed gNB IPs
        if client_ip not in self.allowed_gnb_ips:
            logger.warning(f"AMF: Rejected unauthorized connection attempt from {client_ip}")
            writer.close()
            await writer.wait_closed()
            return

        cur_task = asyncio.current_task()
        if cur_task is not None:
            self._client_tasks.add(cur_task)
        self.active_connections.append(writer)
        gnb_id: Optional[int] = None

        try:
            while self._running:
                try:
                    pdu_bytes = await async_read_frame(reader, max_len=MAX_FRAME_SIZE)
                    if pdu_bytes is None:
                        break
                except asyncio.IncompleteReadError:
                    break
                except ValueError as ve:
                    logger.warning(f"AMF: Frame exceeds max limit or corrupted from {client_ip}: {ve}")
                    break

                try:
                    ngap_msg = decode_ngap_pdu(pdu_bytes)
                except Exception as e:
                    logger.warning(f"AMF: Malformed NGAP PDU from {client_ip}: {e}; sending ErrorIndication")
                    err_bytes = encode_error_indication(
                        cause=("protocol", "abstract-syntax-error-falsely-constructed-message")
                    )
                    await self._send_pdu(writer, err_bytes, client_ip, "ErrorIndication")
                    continue

                resp_bytes, gnb_identified, resp_name = await self._process_message(
                    ngap_msg, pdu_bytes, client_ip, writer, current_gnb_id=gnb_id
                )
                if gnb_identified is not None:
                    gnb_id = gnb_identified
                    self.gnb_sessions[gnb_id] = writer

                if resp_bytes:
                    await self._send_pdu(writer, resp_bytes, client_ip, resp_name or "Response", gnb_id=gnb_id)
        except Exception as exc:
            logger.warning(f"AMF: Client handler exception for {client_ip}: {exc}")
        finally:
            if cur_task is not None:
                self._client_tasks.discard(cur_task)
            if writer in self.active_connections:
                self.active_connections.remove(writer)
            if gnb_id and gnb_id in self.gnb_sessions:
                del self.gnb_sessions[gnb_id]
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass

    async def _process_message(
        self,
        msg: Dict[str, Any],
        raw_bytes: bytes,
        peer_ip: str,
        writer: asyncio.StreamWriter,
        current_gnb_id: Optional[int] = None,
    ) -> Tuple[Optional[bytes], Optional[int], Optional[str]]:
        """Process decoded NGAP message and return (response_bytes, gnb_id, response_name)."""
        msg_name = msg.get("msg_name")
        named_ies = msg.get("named_ies", {})
        gnb_id_detected = None

        if msg_name == "NGSetupRequest":
            # 1. Validate PLMN / TAC
            supported_ta_list = named_ies.get("supported_ta_list", [])
            valid_config = False
            expected_plmn = plmn_to_bytes(self.supported_mcc, self.supported_mnc)
            for ta_item in supported_ta_list:
                tac = ta_item.get("tAC", b"")
                bplmn_list = ta_item.get("broadcastPLMNList", [])
                has_plmn = any(bp.get("pLMNIdentity") == expected_plmn for bp in bplmn_list)
                if (tac == self.supported_tac or tac in getattr(self, "supported_tacs", set())) and has_plmn:
                    valid_config = True
                    break

            # GlobalRANNodeID
            ran_node_id = named_ies.get("global_ran_node_id")
            gnb_num = 1
            if ran_node_id and isinstance(ran_node_id, tuple) and len(ran_node_id) == 2:
                g_dict = ran_node_id[1]
                gnb_id_choice = g_dict.get("gNB-ID")
                if gnb_id_choice and isinstance(gnb_id_choice, tuple) and len(gnb_id_choice) == 2:
                    gnb_num = gnb_id_choice[1][0] if isinstance(gnb_id_choice[1], tuple) else gnb_id_choice[1]
            gnb_id_detected = gnb_num
            if valid_config and gnb_num and "tac" in locals():
                self.gnb_tacs[gnb_num] = tac

            # Check for duplicate active gNB-ID
            if gnb_num in self.gnb_sessions and self.gnb_sessions[gnb_num] != writer:
                logger.warning(f"AMF: Duplicate active gNB-ID {gnb_num} from {peer_ip}; rejecting")
                fail_pdu = encode_ng_setup_failure(
                    cause=("misc", "unspecified"),
                    time_to_wait="v1s",
                )
                return fail_pdu, None, "NGSetupFailure"

            if not valid_config:
                logger.warning(f"AMF: NGSetup rejected: mismatched TAC or PLMN from {peer_ip}")
                fail_pdu = encode_ng_setup_failure(
                    cause=("misc", "unknown-PLMN-or-SNPN"),
                    time_to_wait="v1s",
                )
                return fail_pdu, None, "NGSetupFailure"

            resp_pdu = encode_ng_setup_response(
                amf_name=self.amf_name,
                mcc=self.supported_mcc,
                mnc=self.supported_mnc,
            )
            return resp_pdu, gnb_id_detected, "NGSetupResponse"

        elif msg_name == "UEContextReleaseRequest":
            amf_ue_id = named_ies.get("amf_ue_ngap_id")
            ran_ue_id = named_ies.get("ran_ue_ngap_id")
            cause = named_ies.get("cause", ("radioNetwork", "user-inactivity"))
            if amf_ue_id not in self.ue_contexts:
                logger.warning(f"AMF: Unknown AMF-UE-NGAP-ID {amf_ue_id} in UEContextReleaseRequest")
                return None, None, None
            ctx = self.ue_contexts[amf_ue_id]
            logger.info(f"AMF: Received UEContextReleaseRequest for AMF-UE-NGAP-ID={amf_ue_id}, sending UEContextReleaseCommand")
            cmd_pdu = encode_ue_context_release_command(
                amf_ue_ngap_id=amf_ue_id,
                ran_ue_ngap_id=ran_ue_id or ctx.ran_ue_ngap_id,
                cause=cause,
            )
            return cmd_pdu, current_gnb_id, "UEContextReleaseCommand"

        elif msg_name == "UEContextReleaseComplete":
            amf_ue_id = named_ies.get("amf_ue_ngap_id")
            ran_ue_id = named_ies.get("ran_ue_ngap_id")
            if amf_ue_id in self.ue_contexts:
                ctx = self.ue_contexts[amf_ue_id]
                real_gnb_id = current_gnb_id or ctx.gnb_id or 1
                self.ran_to_amf_map.pop((real_gnb_id, ran_ue_id or ctx.ran_ue_ngap_id), None)
                # TS 23.502 §4.9.1.3.3: UEContextReleaseComplete from the old source gNB after N2 handover
                # releases only source RAN resources; keep the UE CM-CONNECTED on the target gNB.
                if (
                    (current_gnb_id is not None and ctx.gnb_id is not None and current_gnb_id != ctx.gnb_id)
                    or (ran_ue_id is not None and ctx.ran_ue_ngap_id is not None and ran_ue_id != ctx.ran_ue_ngap_id)
                ):
                    logger.info(
                        f"AMF: Received source-gNB UEContextReleaseComplete for AMF-UE-NGAP-ID={amf_ue_id} "
                        f"(old gNB={current_gnb_id}/RAN-ID={ran_ue_id}, active gNB={ctx.gnb_id}/RAN-ID={ctx.ran_ue_ngap_id}); "
                        "keeping UE CM-CONNECTED"
                    )
                    return None, None, None
                ctx.cm_state = "CM-IDLE"
                ctx.n2_connected = False
                logger.info(f"AMF: Received UEContextReleaseComplete for AMF-UE-NGAP-ID={amf_ue_id}, UE is now CM-IDLE")
                if self.pdu_controller:
                    supi = getattr(ctx, "supi", None) or f"imsi-{ctx.amf_ue_ngap_id}"
                    asyncio.create_task(self.pdu_controller.deactivate_up_connection(supi))
            return None, None, None

        elif msg_name == "InitialUEMessage":
            ran_ue_id = named_ies.get("ran_ue_ngap_id")
            nas_pdu = named_ies.get("nas_pdu", b"")
            user_loc = named_ies.get("user_location_information", {})
            cause = named_ies.get("rrc_establishment_cause", "mo-Signalling")
            s_tmsi = named_ies.get("fiveg_s_tmsi")

            # Allocate AMF-UE-NGAP-ID
            amf_ue_id = self.id_allocator.allocate()
            real_gnb_id = current_gnb_id or 1

            is_service_req = False
            if nas_pdu:
                if len(nas_pdu) >= 3 and nas_pdu[0] == 0x7E and nas_pdu[2] == 0x4C:
                    is_service_req = True
                elif len(nas_pdu) >= 10 and nas_pdu[0] == 0x7E and nas_pdu[1] in (1, 2) and (nas_pdu[9] == 0x4C or nas_pdu[7] == 0x4C):
                    is_service_req = True

            if is_service_req:
                existing_ctx = None
                for c_item in list(self.ue_contexts.values()):
                    if getattr(c_item, "fiveg_s_tmsi", None) == s_tmsi or (getattr(c_item, "fiveg_guti", None) and c_item.fiveg_guti.get("tmsi") == (s_tmsi & 0xFFFFFFFF if s_tmsi else -1)):
                        existing_ctx = c_item
                        break
                if not existing_ctx and self.ue_contexts:
                    for c_item in reversed(list(self.ue_contexts.values())):
                        if getattr(c_item, "cm_state", None) == "CM-IDLE" or getattr(c_item, "state", None) == "5GMM-REGISTERED":
                            existing_ctx = c_item
                            break

                if existing_ctx:
                    ctx = existing_ctx
                    ctx.amf_ue_ngap_id = amf_ue_id
                    ctx.ran_ue_ngap_id = ran_ue_id
                    ctx.gnb_id = real_gnb_id
                    self.ue_contexts[amf_ue_id] = ctx
                    self.ran_to_amf_map[(real_gnb_id, ran_ue_id)] = amf_ue_id

                    if getattr(ctx, "paging_timer_handle", None) and getattr(self, "clock", None):
                        try:
                            self.clock.cancel(ctx.paging_timer_handle)
                        except Exception:
                            pass
                        ctx.paging_timer_handle = None

                    rx_count = 0
                    if nas_pdu[1] in (1, 2) and ctx.nas_sec_ctx:
                        try:
                            plain_sr, rx_count, _ = ctx.nas_sec_ctx.unprotect_nas_pdu(nas_pdu, direction=0)
                            ctx.nas_ul_count = max(ctx.nas_ul_count, rx_count + 1)
                            ctx.last_rx_ul_count = rx_count
                        except Exception as e:
                            logger.warning(f"AMF: Service Request integrity failed: {e}")
                            return None, real_gnb_id, None

                    k_amf = ctx.k_amf
                    ctx.k_gnb = derive_k_gnb(k_amf=k_amf, count=rx_count, access_type=1)

                    from emu5g.nas.fgmm import encode_service_accept
                    plain_acc = encode_service_accept()
                    if ctx.nas_sec_ctx and ctx.nas_security_active:
                        protected_acc = ctx.nas_sec_ctx.protect_nas_pdu(plain_acc, sec_hdr_type=2, direction=1)
                        ctx.nas_dl_count += 1
                    else:
                        protected_acc = plain_acc

                    ctx.cm_state = "CM-CONNECTED"
                    ctx.state = "5GMM-REGISTERED"

                    pdu_setup_list = None
                    if getattr(ctx, "pending_n2_sm_info", None):
                        pdu_id, n2_tr = ctx.pending_n2_sm_info
                        pdu_setup_list = [{"pdu_session_id": pdu_id, "sst": 1, "transfer_bytes": n2_tr}]

                    asyncio.create_task(
                        self.send_initial_context_setup_request(
                            amf_ue_ngap_id=amf_ue_id,
                            nas_pdu=protected_acc,
                            pdu_session_resource_setup_list=pdu_setup_list,
                        )
                    )
                    return None, real_gnb_id, None

            is_reg_update = False
            reg_update_type = None
            if nas_pdu:
                if len(nas_pdu) >= 4 and nas_pdu[0] == 0x7E and nas_pdu[2] == 0x41:
                    r_type = nas_pdu[3] & 0x07
                    if r_type in (2, 3):
                        is_reg_update = True
                        reg_update_type = r_type
                elif len(nas_pdu) >= 11 and nas_pdu[0] == 0x7E and nas_pdu[1] in (1, 2) and (nas_pdu[9] == 0x41 or nas_pdu[7] == 0x41):
                    r_type = (nas_pdu[10] & 0x07) if nas_pdu[9] == 0x41 else (nas_pdu[8] & 0x07)
                    if r_type in (2, 3):
                        is_reg_update = True
                        reg_update_type = r_type

            if is_reg_update:
                existing_ctx = None
                for c_item in list(self.ue_contexts.values()):
                    if getattr(c_item, "fiveg_s_tmsi", None) == s_tmsi:
                        existing_ctx = c_item
                        break
                if not existing_ctx and self.ue_contexts:
                    for c_item in reversed(list(self.ue_contexts.values())):
                        if getattr(c_item, "cm_state", None) in ("CM-IDLE", "CM-CONNECTED") or getattr(c_item, "state", None) == "5GMM-REGISTERED":
                            existing_ctx = c_item
                            break

                if existing_ctx:
                    ctx = existing_ctx
                    ctx.amf_ue_ngap_id = amf_ue_id
                    ctx.ran_ue_ngap_id = ran_ue_id
                    ctx.gnb_id = real_gnb_id
                    self.ue_contexts[amf_ue_id] = ctx
                    self.ran_to_amf_map[(real_gnb_id, ran_ue_id)] = amf_ue_id

                    rx_count = 0
                    if nas_pdu[1] in (1, 2) and ctx.nas_sec_ctx:
                        try:
                            plain_req, rx_count, _ = ctx.nas_sec_ctx.unprotect_nas_pdu(nas_pdu, direction=0)
                            ctx.nas_ul_count = max(ctx.nas_ul_count, rx_count + 1)
                            ctx.last_rx_ul_count = rx_count
                        except Exception as e:
                            logger.warning(f"AMF: Registration update integrity failed: {e}")
                            return None, None, None

                    k_amf = ctx.k_amf
                    ctx.k_gnb = derive_k_gnb(k_amf=k_amf, count=rx_count, access_type=1)

                    ctx.cm_state = "CM-CONNECTED"
                    ctx.state = "5GMM-REGISTERED"

                    tac_to_send = self.gnb_tacs.get(real_gnb_id, self.supported_tac)
                    if reg_update_type == 2:
                        nr_cgi = user_loc.get("userLocationInformationNR", {}) if isinstance(user_loc, dict) else {}
                        tai_obj = nr_cgi.get("tAI", {}) if isinstance(nr_cgi, dict) else {}
                        new_tac = tai_obj.get("tAC")
                        if new_tac:
                            tac_to_send = new_tac
                            ctx.supported_tac = new_tac

                    from emu5g.nas.fgmm import build_registration_accept
                    plain_acc = build_registration_accept(
                        mcc=self.supported_mcc,
                        mnc=self.supported_mnc,
                        region_id=getattr(self, "region_id", 1),
                        set_id=getattr(self, "set_id", 1),
                        pointer=getattr(self, "pointer", 0),
                        fiveg_tmsi=getattr(ctx, "fiveg_tmsi", 0x12345678),
                        tac=tac_to_send,
                        sst=1,
                        t3512_value=getattr(self, "t3512_value", 5),
                    )
                    if ctx.nas_sec_ctx and ctx.nas_security_active:
                        protected_acc = ctx.nas_sec_ctx.protect_nas_pdu(plain_acc, sec_hdr_type=2, direction=1)
                        ctx.nas_dl_count += 1
                    else:
                        protected_acc = plain_acc

                    asyncio.create_task(
                        self.send_initial_context_setup_request(
                            amf_ue_ngap_id=amf_ue_id,
                            nas_pdu=protected_acc,
                        )
                    )
                    return None, None, None

            # Create context
            ctx = AmfUeContext(
                amf_ue_ngap_id=amf_ue_id,
                ran_ue_ngap_id=ran_ue_id,
                establishment_cause=cause,
                user_location=user_loc,
            )
            ctx.gnb_id = real_gnb_id

            # Decode NAS
            if nas_pdu:
                try:
                    nas_dec = decode_registration_request(nas_pdu)
                    ctx.suci = nas_dec.get("suci")
                    ctx.supi = nas_dec.get("suci", {}).get("supi")
                    ctx.ngksi = nas_dec.get("ngksi", 7)
                    ctx.security_capabilities = nas_dec.get("ue_sec_cap") or nas_dec.get("sec_cap", {})
                    ctx.reg_request_raw = nas_pdu
                    ctx.state = "5GMM-COMMON-PROCEDURE-INITIATED"
                    ctx.nas_messages_received.append(nas_pdu)
                except Exception as e:
                    logger.warning(f"AMF: Failed to decode NAS Registration Request: {e}")

            self.ue_contexts[amf_ue_id] = ctx
            self.ran_to_amf_map[(real_gnb_id, ran_ue_id)] = amf_ue_id
            logger.info(
                f"AMF: InitialUEMessage processed: gNB={real_gnb_id}, RAN-UE-NGAP-ID={ran_ue_id} -> "
                f"allocated AMF-UE-NGAP-ID={amf_ue_id}, SUPI={ctx.supi}"
            )

            # Trigger 5G-AKA authentication (Review 20 §4.3 item 2)
            if self.auth:
                asyncio.create_task(
                    self.auth.initiate_aka(
                        ctx=ctx,
                        send_nas_callback=lambda b: self.send_downlink_nas_transport(
                            amf_ue_ngap_id=ctx.amf_ue_ngap_id,
                            nas_pdu=b,
                            gnb_id=real_gnb_id,
                        ),
                        mcc=self.supported_mcc,
                        mnc=self.supported_mnc,
                    )
                )

            return None, None, None

        elif msg_name == "UplinkNASTransport":
            amf_ue_id = named_ies.get("amf_ue_ngap_id")
            ran_ue_id = named_ies.get("ran_ue_ngap_id")
            nas_pdu = named_ies.get("nas_pdu", b"")

            if amf_ue_id not in self.ue_contexts:
                logger.warning(f"AMF: Unknown local AMF-UE-NGAP-ID {amf_ue_id}; sending ErrorIndication")
                err_pdu = encode_error_indication(
                    cause=("radioNetwork", "unknown-local-UE-NGAP-ID"),
                    amf_ue_ngap_id=amf_ue_id,
                    ran_ue_ngap_id=ran_ue_id,
                )
                return err_pdu, None, "ErrorIndication"

            ctx = self.ue_contexts[amf_ue_id]
            real_gnb_id = current_gnb_id or 1
            if ran_ue_id != ctx.ran_ue_ngap_id or (ctx.gnb_id is not None and ctx.gnb_id != real_gnb_id):
                logger.warning(
                    f"AMF: Inconsistent remote UE NGAP ID: expected {ctx.ran_ue_ngap_id} from gNB {ctx.gnb_id}, "
                    f"got {ran_ue_id} from gNB {real_gnb_id}; sending ErrorIndication"
                )
                err_pdu = encode_error_indication(
                    cause=("radioNetwork", "inconsistent-remote-UE-NGAP-ID"),
                    amf_ue_ngap_id=amf_ue_id,
                    ran_ue_ngap_id=ran_ue_id,
                )
                return err_pdu, None, "ErrorIndication"

            logger.info(f"AMF: Received UplinkNASTransport for AMF-UE-NGAP-ID={amf_ue_id} ({len(nas_pdu)} bytes)")

            if not nas_pdu or len(nas_pdu) < 3 or nas_pdu[0] != 0x7E:
                logger.warning(f"AMF: Discarding malformed UL NAS PDU ({len(nas_pdu) if nas_pdu else 0} bytes)")
                return None, None, None

            sec_hdr = nas_pdu[1] & 0x0F

            # 1. Security Mode Complete (header type 4)
            if sec_hdr == SEC_HDR_INTEGRITY_CIPHERED_NEW_CTX:
                if self.auth:
                    ok = await self.auth.handle_security_mode_complete(ctx=ctx, nas_pdu=nas_pdu)
                    if not ok:
                        return None, None, None
                ctx.nas_ul_count += 1
                ctx.nas_messages_received.append(nas_pdu)

                # Trigger InitialContextSetupRequest (Task T2.4 per TS 38.413 §8.3.1)
                if self.auto_ics:
                    asyncio.create_task(
                        self.send_initial_context_setup_request(amf_ue_ngap_id=ctx.amf_ue_ngap_id)
                    )
                return None, None, None

            # 2. Protected UL NAS message (header types 1 or 2)
            if sec_hdr in (SEC_HDR_INTEGRITY, SEC_HDR_INTEGRITY_CIPHERED):
                if self.auth:
                    plain_pdu = self.auth.unprotect_ul_nas(ctx=ctx, nas_pdu=nas_pdu)
                    if plain_pdu is None:
                        return None, None, None
                    ctx.nas_ul_count += 1
                    ctx.nas_messages_received.append(plain_pdu)
                    if len(plain_pdu) >= 3 and plain_pdu[2] == 0x5F:
                        self.auth._apply_verified_security_mode_reject(ctx, plain_pdu)
                    elif len(plain_pdu) >= 3 and plain_pdu[2] == 0x43:
                        logger.info(f"AMF: Received Registration Complete for AMF-UE-NGAP-ID={ctx.amf_ue_ngap_id}")
                        self.registration_controller.handle_registration_complete(ctx)
                    elif len(plain_pdu) >= 4 and plain_pdu[2] == 0x41:
                        reg_type = plain_pdu[3] & 0x07
                        logger.info(f"AMF: Received Registration Request in UplinkNASTransport (reg_type={reg_type})")
                        tac_to_send = self.supported_tac
                        from emu5g.nas.fgmm import build_registration_accept
                        plain_acc = build_registration_accept(
                            mcc=self.supported_mcc,
                            mnc=self.supported_mnc,
                            region_id=getattr(self, "region_id", 1),
                            set_id=getattr(self, "set_id", 1),
                            pointer=getattr(self, "pointer", 0),
                            fiveg_tmsi=getattr(ctx, "fiveg_tmsi", 0x12345678),
                            tac=tac_to_send,
                            sst=1,
                            t3512_value=getattr(self, "t3512_value", 5),
                        )
                        if ctx.nas_sec_ctx and ctx.nas_security_active:
                            protected_acc = ctx.nas_sec_ctx.protect_nas_pdu(plain_acc, sec_hdr_type=2, direction=1)
                            ctx.nas_dl_count += 1
                        else:
                            protected_acc = plain_acc
                        if self.trace_callback:
                            self.trace_callback(make_trace_event(
                                run_id=getattr(self, "run_id", ""),
                                ts_sim_ms=self.clock.now_ms() if self.clock else 0,
                                src="AMF",
                                dst=f"UE#{ctx.amf_ue_ngap_id}",
                                iface="N1",
                                proto="nas-5gs",
                                name="Registration accept",
                                kind="msg",
                                raw_hex=protected_acc.hex(),
                                plain_hex=plain_acc.hex(),
                            ))
                        await self.send_downlink_nas_transport(
                            amf_ue_ngap_id=ctx.amf_ue_ngap_id,
                            nas_pdu=protected_acc,
                            gnb_id=real_gnb_id,
                        )
                    elif len(plain_pdu) >= 3 and plain_pdu[2] == 0x67:
                        try:
                            from emu5g.nas.fgsm import decode_ul_nas_transport
                            _dec_ul = decode_ul_nas_transport(plain_pdu)
                            _inner = _dec_ul.get("payload_container", b"")
                            if len(_inner) >= 4 and _inner[3] == 0xCC and self.trace_callback:
                                self.trace_callback(make_trace_event(
                                    run_id=getattr(self, "run_id", ""),
                                    ts_sim_ms=self.clock.now_ms() if self.clock else 0,
                                    src=f"UE#{ctx.amf_ue_ngap_id}",
                                    dst="AMF",
                                    iface="N1",
                                    proto="nas-5gs",
                                    name="PduSessionModificationComplete",
                                    kind="msg",
                                    raw_hex=nas_pdu.hex(),
                                    plain_hex=plain_pdu.hex(),
                                ))
                        except Exception:
                            pass
                        if self.pdu_controller:
                            asyncio.create_task(self.pdu_controller.handle_ul_nas_transport(ctx, plain_pdu))
                    elif len(plain_pdu) >= 3 and plain_pdu[2] == 0x45:
                        asyncio.create_task(self._handle_deregistration_request(ctx, plain_pdu, real_gnb_id))
                    elif len(plain_pdu) >= 3 and plain_pdu[2] == 0x48:
                        self._handle_deregistration_accept(ctx, plain_pdu)
                else:
                    ctx.nas_ul_count += 1
                    ctx.nas_messages_received.append(nas_pdu)
                return None, None, None

            # 3. Plain UL NAS message (header type 0)
            msg_type = nas_pdu[2]
            if self.auth:
                if self.auth.unprotect_ul_nas(ctx=ctx, nas_pdu=nas_pdu) is None:
                    return None, None, None
            elif not is_plain_nas_allowed(msg_type, NAS_DIR_UPLINK, ctx.nas_security_active):
                logger.warning(
                    f"AMF: Discarding unprotected UL NAS message 0x{msg_type:02x} while NAS security is active"
                )
                return None, None, None

            ctx.nas_ul_count += 1
            ctx.nas_messages_received.append(nas_pdu)

            # Dispatch NAS 5GMM message (Review 20 §4.3 item 2 & Task T2.3)
            if msg_type == 0x57:  # Authentication Response
                if self.auth:
                    asyncio.create_task(self._handle_auth_response_and_smc(ctx, nas_pdu))
            elif msg_type == 0x59:  # Authentication Failure
                if self.auth:
                    asyncio.create_task(
                        self.auth.handle_authentication_failure(
                            ctx=ctx,
                            nas_pdu=nas_pdu,
                            send_nas_callback=lambda b: self.send_downlink_nas_transport(
                                amf_ue_id=ctx.amf_ue_ngap_id,
                                nas_pdu=b,
                                gnb_id=ctx.gnb_id,
                            ),
                            mcc=self.supported_mcc,
                            mnc=self.supported_mnc,
                        )
                    )
            elif msg_type == 0x5F:  # Security Mode Reject (plain, before security is active)
                if self.auth:
                    self.auth._apply_verified_security_mode_reject(ctx, nas_pdu)
            elif msg_type == 0x45:
                asyncio.create_task(self._handle_deregistration_request(ctx, nas_pdu, real_gnb_id))
            elif msg_type == 0x48:
                self._handle_deregistration_accept(ctx, nas_pdu)

            return None, None, None

        elif msg_name == "InitialContextSetupResponse":
            amf_ue_id = named_ies.get("amf_ue_ngap_id")
            ran_ue_id = named_ies.get("ran_ue_ngap_id")
            logger.info(
                f"AMF: Received InitialContextSetupResponse for AMF-UE-NGAP-ID={amf_ue_id}, RAN-UE-NGAP-ID={ran_ue_id}"
            )
            if amf_ue_id in self.ue_contexts:
                ctx = self.ue_contexts[amf_ue_id]
                ctx.ics_response_received = True
                if getattr(ctx, "pending_n2_sm_info", None):
                    pdu_id, _ = ctx.pending_n2_sm_info
                    ctx.pending_n2_sm_info = None
                    pdu_ctrl = getattr(self, "pdu_controller", None) or getattr(self, "pdu_manager", None)
                    if pdu_ctrl and hasattr(pdu_ctrl, "activate_up_connection"):
                        asyncio.create_task(pdu_ctrl.activate_up_connection(ctx.supi, pdu_session_id=pdu_id))
            return None, None, None

        elif msg_name == "UERadioCapabilityInfoIndication":
            amf_ue_id = named_ies.get("amf_ue_ngap_id")
            ran_ue_id = named_ies.get("ran_ue_ngap_id")
            cap = named_ies.get("ue_radio_capability")
            if amf_ue_id in self.ue_contexts:
                ctx = self.ue_contexts[amf_ue_id]
                ctx.ue_radio_capability = cap
                logger.info(
                    f"AMF: Stored UERadioCapability for AMF-UE-NGAP-ID={amf_ue_id} "
                    f"({len(cap) if cap else 0} bytes)"
                )
            else:
                logger.warning(
                    f"AMF: Received UERadioCapabilityInfoIndication for unknown AMF-UE-NGAP-ID={amf_ue_id}"
                )
            return None, None, None

        elif msg_name == "PDUSessionResourceModifyResponse":
            amf_ue_id = named_ies.get("amf_ue_ngap_id")
            ran_ue_id = named_ies.get("ran_ue_ngap_id")
            logger.info(f"AMF: Received PDUSessionResourceModifyResponse for AMF-UE-NGAP-ID={amf_ue_id}, RAN-UE-NGAP-ID={ran_ue_id}")
            ctx = self.ue_contexts.get(amf_ue_id)
            if ctx:
                ctx.pdu_session_modified = True
                if self.pdu_controller and hasattr(self.pdu_controller, "handle_pdu_session_resource_modify_response"):
                    asyncio.create_task(self.pdu_controller.handle_pdu_session_resource_modify_response(ctx, msg))
            return None, None, None

        elif msg_name == "PDUSessionResourceSetupResponse":
            amf_ue_id = named_ies.get("amf_ue_ngap_id")
            ran_ue_id = named_ies.get("ran_ue_ngap_id")
            logger.info(
                f"AMF: Received PDUSessionResourceSetupResponse for AMF-UE-NGAP-ID={amf_ue_id}, RAN-UE-NGAP-ID={ran_ue_id}"
            )
            ctx = self.ue_contexts.get(amf_ue_id)
            if ctx and self.pdu_controller:
                asyncio.create_task(self.pdu_controller.handle_pdu_session_resource_setup_response(ctx, msg))
            return None, None, None

        elif msg_name == "PathSwitchRequest":
            amf_ue_id = named_ies.get("amf_ue_ngap_id")
            ran_ue_id = named_ies.get("ran_ue_ngap_id")
            logger.info(
                f"AMF: Received PathSwitchRequest for AMF-UE-NGAP-ID={amf_ue_id}, new RAN-UE-NGAP-ID={ran_ue_id}"
            )
            ctx = self.ue_contexts.get(amf_ue_id)
            if ctx:
                ctx.ran_ue_ngap_id = ran_ue_id
                if current_gnb_id:
                    ctx.gnb_id = current_gnb_id

            switched_sessions = []
            try:
                req_dec = decode_path_switch_request(raw_bytes)
                pdu_sessions = req_dec.get("pdu_sessions", [])
            except Exception:
                pdu_sessions = []

            for s in pdu_sessions:
                pdu_id = s.get("pdu_session_id", 1)
                target_dl_teid = s.get("target_dl_teid", b"\x00\x00\x00\x02")
                target_dl_ip = s.get("target_dl_ip", "127.0.0.3")
                dl_teid_int = int.from_bytes(target_dl_teid, "big") if isinstance(target_dl_teid, (bytes, bytearray)) else int(target_dl_teid)
                if getattr(self, "pdu_controller", None) and ctx:
                    asyncio.create_task(
                        self.pdu_controller.handle_path_switch_sm_update(
                            ctx=ctx,
                            pdu_id=pdu_id,
                            gnb_teid_dl=dl_teid_int,
                            gnb_ip=target_dl_ip,
                        )
                    )
                elif getattr(self, "smf_client", None):
                    try:
                        self.smf_client.update_sm_context(
                            ue_id=getattr(ctx, "supi", ""),
                            pdu_session_id=pdu_id,
                            dl_teid=target_dl_teid,
                            dl_ip=target_dl_ip,
                        )
                    except Exception:
                        pass
                switched_sessions.append({
                    "pdu_session_id": pdu_id,
                    "upf_ip": getattr(self, "upf_ip", "127.0.0.10"),
                    "upf_teid": getattr(self, "upf_teid", b"\x00\x00\x00\x01"),
                })

            if not switched_sessions:
                switched_sessions.append({
                    "pdu_session_id": 1,
                    "upf_ip": "127.0.0.10",
                    "upf_teid": b"\x00\x00\x00\x01",
                })

            k_val = getattr(ctx, "k_gnb", b"\x00" * 32) if ctx else b"\x00" * 32
            ack_bytes = encode_path_switch_request_ack(
                amf_ue_ngap_id=amf_ue_id or 1,
                ran_ue_ngap_id=ran_ue_id or 1,
                pdu_sessions_switched=switched_sessions,
                ncc=0,
                nh_key=k_val,
                sst=1,
            )
            return ack_bytes, current_gnb_id, "PathSwitchRequestAcknowledge"

        elif msg_name == "HandoverRequired":
            amf_ue_id = named_ies.get("amf_ue_ngap_id")
            ran_ue_id = named_ies.get("ran_ue_ngap_id")
            logger.info(
                f"AMF: Received HandoverRequired for AMF-UE-NGAP-ID={amf_ue_id}, source RAN-UE-NGAP-ID={ran_ue_id}"
            )
            ctx = self.ue_contexts.get(amf_ue_id)
            if not ctx:
                logger.warning(f"AMF: HandoverRequired for unknown AMF-UE-NGAP-ID={amf_ue_id}")
                return None, None, None

            current_ncc = getattr(ctx, "ncc", 0)
            next_ncc = (current_ncc + 1) % 8
            k_amf = getattr(ctx, "k_amf", b"\x00" * 32)
            sync_input = getattr(ctx, "nh", None) or getattr(ctx, "k_gnb", b"\x00" * 32)
            if len(sync_input) != 32:
                sync_input = sync_input.ljust(32, b"\x00")[:32]

            nh = derive_nh(k_amf, sync_input)
            ctx.ncc = next_ncc
            ctx.nh = nh
            ctx.source_ran_ue_ngap_id = ran_ue_id
            ctx.source_gnb_id = current_gnb_id or ctx.gnb_id or 1

            target_id = named_ies.get("target_id", {})
            target_pci = 2
            if isinstance(target_id, dict):
                ran_node_id = target_id.get("targetRANNodeID", {})
                global_ran_id = ran_node_id.get("globalRANNodeID", (None, {}))
                if isinstance(global_ran_id, tuple) and len(global_ran_id) == 2:
                    gnb_dict = global_ran_id[1]
                    gnb_choice = gnb_dict.get("gNB-ID")
                    if gnb_choice and isinstance(gnb_choice, tuple) and len(gnb_choice) == 2:
                        target_pci = gnb_choice[1][0] if isinstance(gnb_choice[1], tuple) else gnb_choice[1]

            s_to_t_container = named_ies.get("source_to_target_container", b"")
            upf_ip_ho = getattr(ctx, "upf_ip", getattr(self, "upf_ip", "127.0.0.7"))
            upf_teid_ho = getattr(ctx, "upf_teid", getattr(self, "upf_teid", b"\x00\x00\x00\x01"))
            pdu_sessions_ho = [{
                "pdu_session_id": 1,
                "sst": 1,
                "upf_ip": upf_ip_ho,
                "upf_teid": upf_teid_ho,
            }]

            ho_req_bytes = encode_handover_request(
                amf_ue_ngap_id=amf_ue_id,
                source_to_target_container=s_to_t_container,
                pdu_sessions=pdu_sessions_ho,
                ncc=next_ncc,
                nh=nh,
                upf_ip=upf_ip_ho,
                upf_teid=upf_teid_ho,
            )

            ho_type = named_ies.get("handover_type")
            if ho_type == "fivegs-to-eps" and self.mme_n26_ip and self.mme_n26_port:
                asyncio.create_task(
                    self._handle_interrat_ho_n26_async(
                        ctx, amf_ue_id, ran_ue_id, target_pci, getattr(ctx, "source_gnb_id", 1)
                    )
                )
                return None, current_gnb_id, None

            if target_pci in self.gnb_sessions:
                target_writer = self.gnb_sessions[target_pci]
                asyncio.create_task(
                    self._send_pdu(target_writer, ho_req_bytes, target_writer.get_extra_info("peername")[0], "HandoverRequest", gnb_id=target_pci)
                )
                return None, current_gnb_id, None

            target_handler = getattr(self, "target_gnb_handler", None)
            t_to_s_container = b""
            if target_handler:
                ack_bytes = target_handler(ho_req_bytes)
                if ack_bytes:
                    ack_dec = decode_handover_request_ack(ack_bytes)
                    t_to_s_container = ack_dec.get("target_to_source_container", b"")
                    ctx.target_ran_ue_ngap_id = ack_dec.get("ran_ue_ngap_id")
            else:
                from emu5g.rrc.nr_rrc_dcch import encode_rrc_reconfiguration
                rrc_reconf = encode_rrc_reconfiguration(
                    tx_id=1,
                    reconfiguration_with_sync={
                        "target_pci": target_pci,
                        "new_c_rnti": 0x4601,
                        "t304": "ms1000",
                    },
                )
                t_to_s_container = build_target_to_source_container(rrc_reconf)
                ctx.target_ran_ue_ngap_id = 0x4601

            cmd_bytes = encode_handover_command(
                amf_ue_ngap_id=amf_ue_id,
                ran_ue_ngap_id=ran_ue_id,
                target_to_source_container=t_to_s_container,
                pdu_session_id=1,
            )
            return cmd_bytes, current_gnb_id, "HandoverCommand"

        elif msg_name == "HandoverRequestAcknowledge":
            amf_ue_id = named_ies.get("amf_ue_ngap_id")
            ran_ue_id = named_ies.get("ran_ue_ngap_id")
            t_to_s = named_ies.get("target_to_source_container", b"")
            ctx = self.ue_contexts.get(amf_ue_id)
            if ctx:
                ctx.target_ran_ue_ngap_id = ran_ue_id
                try:
                    from emu5g.ngap.codec import decode_handover_request_ack
                    ack_dec = decode_handover_request_ack(raw_bytes)
                    pdu_sessions = ack_dec.get("pdu_sessions", [])
                    if pdu_sessions:
                        ctx.target_dl_ip = pdu_sessions[0].get("target_dl_ip", "127.0.0.3")
                        ctx.target_dl_teid = pdu_sessions[0].get("target_dl_teid", b"")
                except Exception:
                    pass
                source_gnb = getattr(ctx, "source_gnb_id", 1)
                source_ran = getattr(ctx, "source_ran_ue_ngap_id", 1)
                cmd_bytes = encode_handover_command(
                    amf_ue_ngap_id=amf_ue_id,
                    ran_ue_ngap_id=source_ran,
                    target_to_source_container=t_to_s,
                    pdu_session_id=1,
                )
                if source_gnb in self.gnb_sessions:
                    writer = self.gnb_sessions[source_gnb]
                    asyncio.create_task(
                        self._send_pdu(writer, cmd_bytes, writer.get_extra_info("peername")[0], "HandoverCommand", gnb_id=source_gnb)
                    )
            return None, current_gnb_id, None

        elif msg_name == "HandoverNotify":
            amf_ue_id = named_ies.get("amf_ue_ngap_id")
            ran_ue_id = named_ies.get("ran_ue_ngap_id")
            logger.info(
                f"AMF: Received HandoverNotify for AMF-UE-NGAP-ID={amf_ue_id}, target RAN-UE-NGAP-ID={ran_ue_id}"
            )
            ctx = self.ue_contexts.get(amf_ue_id)
            if ctx:
                ctx.ran_ue_ngap_id = ran_ue_id
                if current_gnb_id:
                    ctx.gnb_id = current_gnb_id

                target_dl_ip = getattr(ctx, "target_dl_ip", getattr(self, "target_dl_ip", "127.0.0.3")) or "127.0.0.3"
                target_teid_raw = getattr(ctx, "target_dl_teid", None) or (ran_ue_id.to_bytes(4, "big") if isinstance(ran_ue_id, int) else b"\x00\x00\x00\x02")
                target_teid_int = int.from_bytes(target_teid_raw, "big") if isinstance(target_teid_raw, (bytes, bytearray)) else int(target_teid_raw)

                if getattr(self, "pdu_controller", None):
                    asyncio.create_task(
                        self.pdu_controller.handle_path_switch_sm_update(
                            ctx=ctx,
                            pdu_id=1,
                            gnb_teid_dl=target_teid_int,
                            gnb_ip=target_dl_ip,
                        )
                    )
                elif getattr(self, "smf_client", None):
                    try:
                        self.smf_client.update_sm_context(
                            ue_id=getattr(ctx, "supi", ""),
                            pdu_session_id=1,
                            dl_teid=target_teid_raw,
                            dl_ip=target_dl_ip,
                        )
                    except Exception:
                        pass

                source_ran_id = getattr(ctx, "source_ran_ue_ngap_id", None)
                source_gnb_id = getattr(ctx, "source_gnb_id", None)
                if source_ran_id:
                    rel_cmd = encode_ue_context_release_command(
                        amf_ue_ngap_id=amf_ue_id,
                        ran_ue_ngap_id=source_ran_id,
                        cause=("radioNetwork", "successful-handover"),
                    )
                    if source_gnb_id and source_gnb_id in self.gnb_sessions:
                        source_writer = self.gnb_sessions[source_gnb_id]
                        asyncio.create_task(
                            self._send_pdu(source_writer, rel_cmd, "127.0.0.2", "UEContextReleaseCommand", gnb_id=source_gnb_id)
                        )
                    elif getattr(self, "source_gnb_handler", None):
                        self.source_gnb_handler(rel_cmd)
                    return None, None, None

            return None, None, None

        return None, None, None

    async def _handle_auth_response_and_smc(self, ctx: AmfUeContext, nas_pdu: bytes) -> None:
        """Process Authentication Response and automatically initiate NAS SMC upon AKA success."""
        send_cb = lambda b: self.send_downlink_nas_transport(
            amf_ue_id=ctx.amf_ue_ngap_id,
            nas_pdu=b,
            gnb_id=ctx.gnb_id,
        )
        ok = await self.auth.handle_authentication_response(
            ctx=ctx,
            nas_pdu=nas_pdu,
            send_nas_callback=send_cb,
        )
        if ok and self.auto_smc and hasattr(self.auth, "initiate_smc"):
            await self.auth.initiate_smc(
                ctx=ctx,
                send_nas_callback=send_cb,
            )

    async def send_downlink_nas_transport(
        self,
        amf_ue_ngap_id: int = 0,
        nas_pdu: bytes = b"",
        gnb_id: int = 1,
        amf_ue_id: Optional[int] = None,
    ) -> None:
        """Transmit DownlinkNASTransport message to gNB for the given UE."""
        if amf_ue_id is not None:
            amf_ue_ngap_id = amf_ue_id
        ctx = self.ue_contexts.get(amf_ue_ngap_id)
        if not ctx:
            raise KeyError(f"No AMF UE context for AMF-UE-NGAP-ID {amf_ue_ngap_id}")

        writer = self.gnb_sessions.get(gnb_id)
        if not writer:
            # Fallback to any active connection
            if not self.active_connections:
                raise ConnectionError("No active gNodeB connection to transmit DownlinkNASTransport")
            writer = self.active_connections[0]

        dl_pdu = encode_downlink_nas_transport(
            amf_ue_ngap_id=amf_ue_ngap_id,
            ran_ue_ngap_id=ctx.ran_ue_ngap_id,
            nas_pdu=nas_pdu,
        )
        ctx.nas_dl_count += 1
        peername = writer.get_extra_info("peername")
        dst_ip = peername[0] if peername else "127.0.0.2"
        await self._send_pdu(writer, dl_pdu, dst_ip, "DownlinkNASTransport", gnb_id=gnb_id)

    async def send_ue_context_release_command(
        self,
        amf_ue_ngap_id: int,
        ran_ue_ngap_id: Optional[int] = None,
        cause: Any = ("nas", "normal-release"),
        gnb_id: int = 1,
    ) -> None:
        """Send NGAP UEContextReleaseCommand to gNB (TS 38.413 §8.3.3)."""
        ctx = self.ue_contexts.get(amf_ue_ngap_id)
        ran_id = ran_ue_ngap_id if ran_ue_ngap_id is not None else (ctx.ran_ue_ngap_id if ctx else 1)
        rel_cmd = encode_ue_context_release_command(
            amf_ue_ngap_id=amf_ue_ngap_id,
            ran_ue_ngap_id=ran_id,
            cause=cause,
        )
        writer = self.gnb_sessions.get(gnb_id)
        if not writer and self.active_connections:
            writer = self.active_connections[0]
        if writer:
            peername = writer.get_extra_info("peername")
            dst_ip = peername[0] if peername else "127.0.0.2"
            await self._send_pdu(writer, rel_cmd, dst_ip, "UEContextReleaseCommand", gnb_id=gnb_id)

    async def _handle_deregistration_request(self, ctx: AmfUeContext, plain_pdu: bytes, gnb_id: int) -> None:
        """Handle incoming NAS 5GMM Deregistration Request from UE (TS 24.501 §5.5.2.2)."""
        from emu5g.nas.fgmm import (
            decode_deregistration_request_ue_originating,
            encode_deregistration_accept_ue_originating,
        )
        try:
            decoded = decode_deregistration_request_ue_originating(plain_pdu)
        except Exception as e:
            logger.warning(f"AMF: Failed to decode Deregistration Request: {e}")
            decoded = {"switch_off": False}

        switch_off = decoded.get("switch_off", False)
        logger.info(
            f"AMF: Received Deregistration Request from AMF-UE-NGAP-ID={ctx.amf_ue_ngap_id} (switch_off={switch_off})"
        )

        ctx.state = "5GMM-DEREGISTERED"
        if getattr(self, "registration_controller", None):
            self.registration_controller.cancel_t3550(ctx)

        if switch_off:
            logger.info("AMF: Switch-off deregistration: Releasing context immediately without Deregistration Accept")
            await self.send_ue_context_release_command(
                amf_ue_ngap_id=ctx.amf_ue_ngap_id,
                ran_ue_ngap_id=ctx.ran_ue_ngap_id,
                cause=("nas", "deregister"),
                gnb_id=gnb_id,
            )
        else:
            plain_acc = encode_deregistration_accept_ue_originating()
            if ctx.nas_sec_ctx and ctx.nas_security_active:
                wire_acc = ctx.nas_sec_ctx.protect_nas_pdu(
                    plain_pdu=plain_acc,
                    sec_hdr_type=2,
                    direction=1,
                )
                ctx.nas_dl_count += 1
            else:
                wire_acc = plain_acc

            await self.send_downlink_nas_transport(
                amf_ue_ngap_id=ctx.amf_ue_ngap_id,
                nas_pdu=wire_acc,
                gnb_id=gnb_id,
            )
            await self.send_ue_context_release_command(
                amf_ue_ngap_id=ctx.amf_ue_ngap_id,
                ran_ue_ngap_id=ctx.ran_ue_ngap_id,
                cause=("nas", "normal-release"),
                gnb_id=gnb_id,
            )

    async def send_network_deregistration_request(
        self,
        ctx: AmfUeContext,
        cause: Optional[int] = None,
        re_registration_required: bool = False,
        gnb_id: Optional[int] = None,
    ) -> None:
        """AMF initiates network-terminated deregistration procedure (TS 24.501 §5.5.2.3)."""
        from emu5g.nas.fgmm import encode_deregistration_request_ue_terminated
        plain_req = encode_deregistration_request_ue_terminated(
            cause=cause,
            re_registration_required=re_registration_required,
        )
        if ctx.nas_sec_ctx and ctx.nas_security_active:
            wire_req = ctx.nas_sec_ctx.protect_nas_pdu(
                plain_pdu=plain_req,
                sec_hdr_type=2,
                direction=1,
            )
            ctx.nas_dl_count += 1
        else:
            wire_req = plain_req

        target_gnb = gnb_id if gnb_id is not None else (getattr(ctx, "gnb_id", 1) or 1)
        self._start_t3522(ctx)
        await self.send_downlink_nas_transport(
            amf_ue_ngap_id=ctx.amf_ue_ngap_id,
            nas_pdu=wire_req,
            gnb_id=target_gnb,
        )

    def _start_t3522(self, ctx: AmfUeContext) -> None:
        """Start T3522 timer (TS 24.501 §10.2: 6 seconds) for network-initiated deregistration."""
        self._cancel_t3522(ctx)
        now_ms = self.clock.now_ms() if self.clock else 0
        if self.clock:
            ctx.t3522_handle = self.clock.call_at(
                now_ms + 6000,
                lambda: self._on_t3522_expired(ctx),
            )
        if getattr(self, "trace_callback", None):
            self.trace_callback(make_trace_event(
                run_id=getattr(self, "run_id", "deregistration"),
                ts_sim_ms=now_ms,
                src="AMF",
                dst=f"UE#{ctx.amf_ue_ngap_id}",
                iface="N1",
                name="T3522 started",
                kind="timer",
            ))

    def _cancel_t3522(self, ctx: AmfUeContext) -> None:
        """Cancel T3522 timer."""
        if getattr(ctx, "t3522_handle", None) is not None and self.clock:
            try:
                self.clock.cancel(ctx.t3522_handle)
            except Exception:
                pass
            ctx.t3522_handle = None

    def _on_t3522_expired(self, ctx: AmfUeContext) -> None:
        """Handle T3522 timer expiry (TS 24.501 §5.5.2.3.4): abort and mark deregistered."""
        logger.warning(f"AMF: Timer T3522 expired for AMF-UE-NGAP-ID={ctx.amf_ue_ngap_id}")
        ctx.t3522_handle = None
        ctx.state = "5GMM-DEREGISTERED"

    def _handle_deregistration_accept(self, ctx: AmfUeContext, plain_pdu: bytes) -> None:
        """Handle incoming Deregistration Accept (UE terminated) from UE."""
        logger.info(f"AMF: Received Deregistration Accept from AMF-UE-NGAP-ID={ctx.amf_ue_ngap_id}")
        self._cancel_t3522(ctx)
        ctx.state = "5GMM-DEREGISTERED"

    def _on_retransmit_registration_accept(self, ctx: AmfUeContext, nas_pdu: bytes) -> None:
        """Retransmit Registration Accept via DownlinkNASTransport per TS 24.501 §5.5.1.2.8 a."""
        coro = self.send_downlink_nas_transport(
            amf_ue_ngap_id=ctx.amf_ue_ngap_id,
            nas_pdu=nas_pdu,
            gnb_id=getattr(ctx, "gnb_id", 1) or 1,
        )
        loop = getattr(self, "_loop", None)
        if loop and loop.is_running():
            asyncio.run_coroutine_threadsafe(coro, loop)
        else:
            try:
                loop = asyncio.get_running_loop()
                loop.create_task(coro)
            except RuntimeError:
                try:
                    loop = asyncio.get_event_loop()
                    if loop.is_running():
                        asyncio.run_coroutine_threadsafe(coro, loop)
                    else:
                        loop.run_until_complete(coro)
                except Exception as e:
                    logger.warning(f"AMF: Could not dispatch DownlinkNASTransport retransmission: {e}")

    async def send_initial_context_setup_request(
        self,
        amf_ue_ngap_id: int,
        nas_pdu: Optional[bytes] = None,
        core_network_assistance_info: Optional[Dict[str, Any]] = None,
        pdu_session_resource_setup_list: Optional[List[Dict[str, Any]]] = None,
    ) -> None:
        """Construct and send NGAP InitialContextSetupRequest to gNB (TS 38.413 §8.3.1).

        Derives K_gNB per TS 33.501 Annex A.9:
            K_gNB = KDF(K_AMF, 0x6E, UL NAS COUNT of latest UL NAS message, access_type=0x01)
        """
        ctx = self.ue_contexts.get(amf_ue_ngap_id)
        if not ctx:
            logger.warning(f"AMF: Cannot send InitialContextSetupRequest; unknown AMF-UE-NGAP-ID {amf_ue_ngap_id}")
            return
        if not ctx.k_amf:
            logger.warning(f"AMF: Cannot send InitialContextSetupRequest; no K_AMF in UE context {amf_ue_ngap_id}")
            return

        ul_count = getattr(ctx, "last_rx_ul_count", 0)
        k_gnb = derive_k_gnb(k_amf=ctx.k_amf, count=ul_count, access_type=1)
        ctx.k_gnb = k_gnb

        # Convert security capabilities from registration request to 16-bit bitstrings (TS 38.413 §9.3.1.86)
        sec_cap = getattr(ctx, "security_capabilities", None)
        ngap_caps = nas_security_capabilities_to_ngap(sec_cap)
        if ngap_caps is None:
            logger.warning(
                f"AMF: Cannot send InitialContextSetupRequest; missing or empty UESecurityCapabilities in UE context {amf_ue_ngap_id}"
            )
            return
        nr_enc, nr_int = ngap_caps

        if nas_pdu is None and getattr(self, "auto_accept", False) and self.auth:
            nas_pdu = self.registration_controller.build_protected_registration_accept(
                ctx=ctx,
                auth_controller=self.auth,
                mcc=self.supported_mcc,
                mnc=self.supported_mnc,
                tac=self.supported_tac,
                sst=1,
                run_id=self.run_id,
            )

        ics_pdu = encode_initial_context_setup_request(
            amf_ue_ngap_id=ctx.amf_ue_ngap_id,
            ran_ue_ngap_id=ctx.ran_ue_ngap_id,
            k_gnb=k_gnb,
            mcc=self.supported_mcc,
            mnc=self.supported_mnc,
            region_id=getattr(self, "region_id", 1),
            set_id=getattr(self, "set_id", 1),
            pointer=getattr(self, "pointer", 0),
            sst=1,
            nr_enc=nr_enc,
            nr_int=nr_int,
            nas_pdu=nas_pdu,
            core_network_assistance_info=core_network_assistance_info,
            pdu_session_resource_setup_list=pdu_session_resource_setup_list,
        )

        real_gnb_id = ctx.gnb_id or 1
        writer = self.gnb_sessions.get(real_gnb_id)
        if not writer:
            if not self.active_connections:
                logger.warning("AMF: No active gNodeB connection to transmit InitialContextSetupRequest")
                return
            writer = self.active_connections[0]

        peername = writer.get_extra_info("peername")
        dst_ip = peername[0] if peername else "127.0.0.2"
        await self._send_pdu(writer, ics_pdu, dst_ip, "InitialContextSetupRequest", gnb_id=real_gnb_id)
        logger.info(
            f"AMF: Sent InitialContextSetupRequest to gNB {real_gnb_id} for AMF-UE-NGAP-ID={ctx.amf_ue_ngap_id}, "
            f"RAN-UE-NGAP-ID={ctx.ran_ue_ngap_id}"
        )

    async def _send_pdu(
        self,
        writer: asyncio.StreamWriter,
        pdu_bytes: bytes,
        dst_ip: str,
        name: str,
        gnb_id: Optional[int] = None,
    ) -> None:
        """Send framed PDU over TCP and emit trace event with SCTP PPID 60."""
        send_frame(writer, pdu_bytes)
        await writer.drain()

        if self.trace_callback:
            ts_sim = self.clock.now_ms() if self.clock else 0
            ev = make_trace_event(
                run_id=self.run_id,
                ts_sim_ms=ts_sim,
                src="AMF",
                dst=f"gNB#{gnb_id}" if gnb_id else "gNB",
                iface="N2",
                proto="ngap",
                name=name,
                kind="msg",
                raw_hex=pdu_bytes.hex(),
                plain_hex=pdu_bytes.hex(),
                l4={
                    "proto": "sctp",
                    "src": f"{self.ip}:{self.port}",
                    "dst": f"{dst_ip}:38412",
                    "ppid": 60,
                },
            )
            self.trace_callback(ev)


    def handle_n2_handover_message(self, raw_bytes: bytes, gnb_id: int = 1) -> Optional[bytes]:
        """Process an N2 Handover message directly (HandoverRequired -> HandoverCommand, HandoverNotify -> UEContextReleaseCommand)."""
        msg = decode_ngap_pdu(raw_bytes)
        msg_name = msg.get("msg_name")
        named_ies = msg.get("named_ies", {})

        if msg_name == "HandoverRequired":
            amf_ue_id = named_ies.get("amf_ue_ngap_id")
            ran_ue_id = named_ies.get("ran_ue_ngap_id")
            ctx = self.ue_contexts.get(amf_ue_id)
            if not ctx:
                return None

            current_ncc = getattr(ctx, "ncc", 0)
            next_ncc = (current_ncc + 1) % 8
            k_amf = getattr(ctx, "k_amf", b"\x00" * 32)
            sync_input = getattr(ctx, "nh", None) or getattr(ctx, "k_gnb", b"\x00" * 32)
            if len(sync_input) != 32:
                sync_input = sync_input.ljust(32, b"\x00")[:32]

            nh = derive_nh(k_amf, sync_input)
            ctx.ncc = next_ncc
            ctx.nh = nh
            ctx.source_ran_ue_ngap_id = ran_ue_id
            ctx.source_gnb_id = gnb_id

            target_id = named_ies.get("target_id", {})
            target_pci = 2
            if isinstance(target_id, dict):
                ran_node_id = target_id.get("targetRANNodeID", {})
                global_ran_id = ran_node_id.get("globalRANNodeID", (None, {}))
                if isinstance(global_ran_id, tuple) and len(global_ran_id) == 2:
                    gnb_dict = global_ran_id[1]
                    gnb_choice = gnb_dict.get("gNB-ID")
                    if gnb_choice and isinstance(gnb_choice, tuple) and len(gnb_choice) == 2:
                        target_pci = gnb_choice[1][0] if isinstance(gnb_choice[1], tuple) else gnb_choice[1]

            s_to_t_container = named_ies.get("source_to_target_container", b"")
            upf_ip_ho = getattr(ctx, "upf_ip", getattr(self, "upf_ip", "127.0.0.7"))
            upf_teid_ho = getattr(ctx, "upf_teid", getattr(self, "upf_teid", b"\x00\x00\x00\x01"))
            pdu_sessions_ho = [{
                "pdu_session_id": 1,
                "sst": 1,
                "upf_ip": upf_ip_ho,
                "upf_teid": upf_teid_ho,
            }]

            ho_req_bytes = encode_handover_request(
                amf_ue_ngap_id=amf_ue_id,
                source_to_target_container=s_to_t_container,
                pdu_sessions=pdu_sessions_ho,
                ncc=next_ncc,
                nh=nh,
                upf_ip=upf_ip_ho,
                upf_teid=upf_teid_ho,
            )

            target_handler = getattr(self, "target_gnb_handler", None)
            t_to_s_container = b""
            if target_handler:
                ack_bytes = target_handler(ho_req_bytes)
                if ack_bytes:
                    ack_dec = decode_handover_request_ack(ack_bytes)
                    t_to_s_container = ack_dec.get("target_to_source_container", b"")
                    ctx.target_ran_ue_ngap_id = ack_dec.get("ran_ue_ngap_id")
            else:
                from emu5g.rrc.nr_rrc_dcch import encode_rrc_reconfiguration
                rrc_reconf = encode_rrc_reconfiguration(
                    tx_id=1,
                    reconfiguration_with_sync={
                        "target_pci": target_pci,
                        "new_c_rnti": 0x4601,
                        "t304": "ms1000",
                    },
                )
                t_to_s_container = build_target_to_source_container(rrc_reconf)
                ctx.target_ran_ue_ngap_id = 0x4601

            cmd_bytes = encode_handover_command(
                amf_ue_ngap_id=amf_ue_id,
                ran_ue_ngap_id=ran_ue_id,
                target_to_source_container=t_to_s_container,
                pdu_session_id=1,
            )
            return cmd_bytes

        elif msg_name == "HandoverNotify":
            amf_ue_id = named_ies.get("amf_ue_ngap_id")
            ran_ue_id = named_ies.get("ran_ue_ngap_id")
            ctx = self.ue_contexts.get(amf_ue_id)
            if ctx:
                ctx.ran_ue_ngap_id = ran_ue_id
                ctx.gnb_id = gnb_id
                if getattr(self, "smf_client", None):
                    try:
                        self.smf_client.update_sm_context(
                            ue_id=getattr(ctx, "supi", ""),
                            pdu_session_id=1,
                            dl_teid=ran_ue_id.to_bytes(4, "big") if isinstance(ran_ue_id, int) else b"\x00\x00\x00\x02",
                            dl_ip=getattr(self, "target_dl_ip", "127.0.0.3"),
                        )
                    except Exception:
                        pass

                source_ran_id = getattr(ctx, "source_ran_ue_ngap_id", None)
                if source_ran_id:
                    rel_cmd = encode_ue_context_release_command(
                        amf_ue_ngap_id=amf_ue_id,
                        ran_ue_ngap_id=source_ran_id,
                        cause=("radioNetwork", "successful-handover"),
                    )
                    if getattr(self, "source_gnb_handler", None):
                        self.source_gnb_handler(rel_cmd)
                    return rel_cmd

        return None

    def handle_registration_request_pdu(
        self,
        nas_pdu: bytes,
        user_loc: Optional[Dict[str, Any]] = None,
        ue_ctx: Optional[AmfUeContext] = None,
        new_tac: Optional[bytes] = None,
    ) -> bytes:
        """Synchronously process a Registration Request PDU (Periodic or Mobility) and return protected Registration Accept."""
        ctx = ue_ctx
        if ctx is None:
            for c_item in reversed(list(self.ue_contexts.values())):
                if getattr(c_item, "nas_sec_ctx", None):
                    ctx = c_item
                    break
        if not ctx:
            raise KeyError("No active AMF UE Context found for registration request")

        plain_bytes = nas_pdu
        if len(nas_pdu) >= 3 and nas_pdu[0] == 0x7E:
            sec_hdr = nas_pdu[1] & 0x0F
            if sec_hdr in (1, 2) and ctx.nas_sec_ctx:
                plain_bytes, rx_count, _ = ctx.nas_sec_ctx.unprotect_nas_pdu(nas_pdu, direction=0)
                ctx.nas_ul_count = max(ctx.nas_ul_count, rx_count + 1)
                ctx.last_rx_ul_count = rx_count
            elif sec_hdr == 0:
                plain_bytes = nas_pdu

        dec = decode_registration_request(plain_bytes)
        reg_type = dec.get("reg_type", 1)

        tac_to_send = new_tac or getattr(ctx, "supported_tac", self.supported_tac)
        from emu5g.nas.fgmm import build_registration_accept
        plain_acc = build_registration_accept(
            mcc=self.supported_mcc,
            mnc=self.supported_mnc,
            region_id=getattr(self, "region_id", 1),
            set_id=getattr(self, "set_id", 1),
            pointer=getattr(self, "pointer", 0),
            fiveg_tmsi=getattr(ctx, "fiveg_tmsi", 0x12345678),
            tac=tac_to_send,
            sst=1,
            t3512_value=getattr(self, "t3512_value", 5),
        )
        if ctx.nas_sec_ctx and ctx.nas_security_active:
            protected_acc = ctx.nas_sec_ctx.protect_nas_pdu(plain_acc, sec_hdr_type=2, direction=1)
            ctx.nas_dl_count += 1
        else:
            protected_acc = plain_acc
        return protected_acc

    async def _ensure_n26_transport(self) -> None:
        """Ensure real UDP GTPv2-C N26 socket is bound for AMF<->MME signaling."""
        if self._n26_transport and not self._n26_transport.is_closing():
            return
        loop = asyncio.get_running_loop()
        amf = self

        class _AmfN26Proto(asyncio.DatagramProtocol):
            def datagram_received(self, data: bytes, addr: Tuple[str, int]) -> None:
                amf._on_n26_datagram(data, addr)

        t, _ = await loop.create_datagram_endpoint(_AmfN26Proto, local_addr=(self.ip, 0))
        self._n26_transport = t
        self.n26_port = t.get_extra_info("sockname")[1]

    def _on_n26_datagram(self, data: bytes, addr: Tuple[str, int]) -> None:
        """Handle incoming GTPv2-C messages from MME over N26 UDP socket."""
        try:
            msg = parse_gtpv2_msg(data)
        except Exception as exc:
            logger.debug("AMF N26 invalid GTPv2-C datagram: %s", exc)
            return
        mtype = msg.get("msg_type")
        if mtype == MSG_FORWARD_RELOCATION_RESPONSE:
            fut = self._pending_n26_reqs.pop(msg["seq"], None)
            if fut and not fut.done():
                fut.set_result(data)
            return
        if mtype == MSG_FORWARD_RELOCATION_COMPLETE_NOTIFICATION:
            ack = build_gtpv2_msg(
                msg_type=MSG_FORWARD_RELOCATION_COMPLETE_ACK,
                teid=msg.get("teid", 0),
                seq=msg["seq"],
                ies=[make_cause_ie(CAUSE_REQUEST_ACCEPTED)],
            )
            if self.trace_callback:
                now_ms = self.clock.now_ms() if self.clock else 0
                self.trace_callback(make_trace_event(
                    run_id=self.run_id,
                    ts_sim_ms=now_ms,
                    src="AMF",
                    dst="MME",
                    kind="msg",
                    name="ForwardRelocationCompleteAcknowledge",
                    proto="gtpv2",
                    iface="N26",
                    raw_hex=ack.hex(),
                    l4={"src": f"{self.ip}:{self.n26_port}", "dst": f"{addr[0]}:{addr[1]}"},
                ))
            if self._n26_transport and not self._n26_transport.is_closing():
                self._n26_transport.sendto(ack, addr)

    async def _handle_interrat_ho_n26_async(
        self,
        ctx: Any,
        amf_ue_id: int,
        ran_ue_id: int,
        target_pci: int,
        source_gnb: int,
    ) -> None:
        """Forward Inter-RAT 5G->4G handover request to MME over real UDP GTPv2-C N26 socket."""
        try:
            await self._ensure_n26_transport()
            supi = getattr(ctx, "supi", "imsi-001010000000001")
            imsi = supi.replace("imsi-", "")
            k_amf = getattr(ctx, "k_amf", None) or (b"\x11" * 32)
            dl_nas_count = int(getattr(ctx, "nas_dl_count", 0))
            kasme_prime = derive_k_asme_prime(k_amf, dl_nas_count=dl_nas_count)

            amf_n26_teid = 5000 + amf_ue_id
            self._n26_teid_to_amf[amf_n26_teid] = (amf_ue_id, ran_ue_id, source_gnb)
            seq = self._n26_gtp_seq
            self._n26_gtp_seq = (self._n26_gtp_seq + 1) & 0xFFFFFF or 1

            fr_req = build_gtpv2_msg(
                msg_type=MSG_FORWARD_RELOCATION_REQUEST,
                teid=0,
                seq=seq,
                ies=[
                    make_imsi_ie(imsi),
                    make_f_teid_ie(IFACE_S10_S3_N26, amf_n26_teid, self.ip),
                    make_mm_context_eps_ie(kasme=kasme_prime, dl_nas_count=dl_nas_count, ul_nas_count=0, ksi_asme=1),
                    make_bearer_context_ie(make_ebi_ie(5)),
                ],
            )
            loop = asyncio.get_running_loop()
            fut: asyncio.Future[bytes] = loop.create_future()
            self._pending_n26_reqs[seq] = fut
            if self.trace_callback:
                now_ms = self.clock.now_ms() if self.clock else 0
                self.trace_callback(make_trace_event(
                    run_id=self.run_id,
                    ts_sim_ms=now_ms,
                    src="AMF",
                    dst="MME",
                    kind="msg",
                    name="ForwardRelocationRequest",
                    proto="gtpv2",
                    iface="N26",
                    raw_hex=fr_req.hex(),
                    l4={"src": f"{self.ip}:{self.n26_port}", "dst": f"{self.mme_n26_ip}:{self.mme_n26_port}"},
                ))
            assert self._n26_transport is not None
            self._n26_transport.sendto(fr_req, (self.mme_n26_ip, self.mme_n26_port))

            fr_resp_bytes = await asyncio.wait_for(fut, timeout=10.0)
            fr_resp = parse_gtpv2_msg(fr_resp_bytes)
            lte_rrc_bytes = b""
            for ie in fr_resp.get("ies", []):
                if ie["type"] == IE_F_CONTAINER:
                    lte_rrc_bytes = decode_f_container_ie(ie["val"])["data"]
                elif ie["type"] == IE_F_TEID:
                    ctx.mme_n26_teid = decode_f_teid_ie(ie["val"])["teid"]

            cmd_bytes = encode_handover_command(
                amf_ue_ngap_id=amf_ue_id,
                ran_ue_ngap_id=ran_ue_id,
                target_to_source_container=lte_rrc_bytes,
                pdu_session_id=1,
                handover_type="fivegs-to-eps",
                nas_security_parameters=dl_nas_count.to_bytes(4, "big"),
            )
            src_writer = self.gnb_sessions.get(source_gnb)
            if src_writer:
                peer = src_writer.get_extra_info("peername")
                dst_ip = peer[0] if peer else "127.0.0.2"
                await self._send_pdu(src_writer, cmd_bytes, dst_ip, "HandoverCommand", gnb_id=source_gnb)
        except Exception as e:
            logger.error(f"AMF N26 Inter-RAT handover error: {e}")
