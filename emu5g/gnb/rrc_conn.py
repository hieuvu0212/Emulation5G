from emu5g.common.ids import IdAllocator
from emu5g.crypto.kdf import (
    derive_k_gnb_star,
    derive_k_rrc_enc,
    derive_k_rrc_int,
    derive_k_up_enc,
    derive_k_up_int,
)
from emu5g.rrc.nr_rrc_dcch import (
    decode_rrc_resume_request,
    encode_rrc_release,
    decode_rrc_release,
    encode_rrc_resume,
    decode_rrc_resume,
    decode_rrc_resume_complete,
    verify_resume_mac_i,
    encode_rrc_reestablishment,
    decode_rrc_reestablishment_complete,
    verify_short_mac_i,
    encode_logged_measurement_configuration,
    decode_logged_measurement_configuration,
    encode_ue_information_request,
    decode_ue_information_request,
    decode_ue_information_response,
    encode_mobility_from_nr_command,
)
"""gNB RRC Connection and Contention Resolution Controller (Task T1.1 per TS 38.331 and TS 38.321).

Handles:
- PRACH Msg1 reception and RAR Msg2 transmission with TC-RNTI allocation.
- Msg3 RRCSetupRequest reception, defensive validation, and decoding.
- Contention resolution MAC CE generation (48-bit CCCH SDU prefix).
- Msg4 RRCSetup or RRCReject encoding and transmission.
- Allocation and storage of UE context indexed by C-RNTI.
- Initializing gNB PDCP SRB1 entity.
- TraceEvent emission for collector and pcapng generation.
"""

import asyncio
from binascii import unhexlify
import logging
import struct
from typing import Any, Callable, Dict, List, Optional, Tuple
import uuid

from emu5g.common.simclock import LocalClock
from emu5g.common.trace import make_trace_event, format_node_name
from emu5g.protocols.pdcp import PdcpEntity, PdcpIntegrityError
from emu5g.protocols.sdap import SdapEntity
from emu5g.rrc.nr_rrc_ccch import (
    build_contention_resolution_ce,
    build_mac_dl_sch_pdu,
    decode_rrc_setup_request,
    decode_rrc_reestablishment_request,
    encode_rrc_reject,
    encode_rrc_setup,
)
from emu5g.crypto.kdf import derive_k_rrc_enc, derive_k_rrc_int, derive_k_up_enc, derive_k_up_int
from emu5g.ngap.codec import (
    encode_ue_radio_access_capability_information,
    encode_path_switch_request,
    decode_path_switch_request_ack,
    encode_handover_required,
    decode_handover_required,
    encode_handover_command,
    decode_handover_command,
    encode_handover_request,
    decode_handover_request,
    encode_handover_request_ack,
    decode_handover_request_ack,
    encode_handover_notify,
    decode_handover_notify,
    build_target_to_source_container,
)
from emu5g.xnap.codec import (
    encode_handover_request as xnap_encode_handover_request,
    decode_handover_request as xnap_decode_handover_request,
    encode_handover_request_ack as xnap_encode_handover_request_ack,
    decode_handover_request_ack as xnap_decode_handover_request_ack,
    encode_sn_status_transfer,
    decode_sn_status_transfer,
    encode_ue_context_release,
    decode_ue_context_release,
)
from emu5g.rrc.nr_rrc_dcch import (
    decode_rrc_security_mode_complete,
    decode_rrc_security_mode_failure,
    decode_rrc_setup_complete,
    decode_rrc_ue_capability_information,
    decode_ul_information_transfer,
    encode_dl_information_transfer,
    encode_rrc_security_mode_command,
    encode_rrc_ue_capability_enquiry,
    encode_rrc_reconfiguration,
    decode_rrc_reconfiguration_complete,
    decode_measurement_report,
)

logger = logging.getLogger(__name__)


class GnbRrcConnController:
    """Manages gNodeB RRC setup, contention resolution, and UE context storage."""

    def __init__(
        self,
        cell_id: str = "gnb1",
        clock: Optional[LocalClock] = None,
        pci: int = 1,
        ip: str = "127.0.0.2",
        reject_mode: bool = False,
        reject_wait_time_s: int = 2,
        trace_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
        run_id: Optional[str] = None,
        n2_client: Optional[Any] = None,
        send_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
        air_client: Optional[Any] = None,
        bi: Optional[int] = None,
        require_ciphering: bool = True,
        integ_algos: Tuple[str, ...] = ("nia2",),
        ciph_algos: Tuple[str, ...] = ("nea2", "nea0"),
        auto_capability_enquiry: bool = False,
        nr_arfcn: int = 600000,
        auto_meas_config: bool = False,
        default_meas_config: Optional[Dict[str, Any]] = None,
        inactivity_timeout_s: Optional[float] = None,
        eps_fallback_mode: Optional[str] = None,
        redirect_earfcn: int = 1850,
        target_enb_pci: int = 2,
        world: Optional[Any] = None,
        auto_mdt: bool = False,
        mdt_logging_interval: str = "ms1280",
        mdt_logging_duration: str = "min10",
    ):
        if isinstance(integ_algos, str):
            raise TypeError(f"integ_algos must be a sequence of algorithm names, got str '{integ_algos}'")
        if isinstance(ciph_algos, str):
            raise TypeError(f"ciph_algos must be a sequence of algorithm names, got str '{ciph_algos}'")

        if isinstance(integ_algos, (set, frozenset)):
            raise TypeError("integ_algos cannot be a set or frozenset (order defines priority)")
        if isinstance(ciph_algos, (set, frozenset)):
            raise TypeError("ciph_algos cannot be a set or frozenset (order defines priority)")

        try:
            integ_algos = tuple(integ_algos)
        except TypeError as e:
            raise TypeError(f"integ_algos must be iterable, got {type(integ_algos).__name__}") from e

        try:
            ciph_algos = tuple(ciph_algos)
        except TypeError as e:
            raise TypeError(f"ciph_algos must be iterable, got {type(ciph_algos).__name__}") from e

        for a in integ_algos:
            if not isinstance(a, str):
                raise TypeError(f"integ_algos elements must be str, got {type(a).__name__} ({a})")
        for a in ciph_algos:
            if not isinstance(a, str):
                raise TypeError(f"ciph_algos elements must be str, got {type(a).__name__} ({a})")

        if not integ_algos:
            raise ValueError("integ_algos cannot be empty")
        if not ciph_algos:
            raise ValueError("ciph_algos cannot be empty")

        if require_ciphering:
            ciph_non_zero = [a for a in ciph_algos if a != "nea0"]
            if not ciph_non_zero:
                raise ValueError("require_ciphering=True requires at least one ciphering algorithm other than 'nea0'")

        for a in integ_algos:
            if a not in {"nia2"}:
                raise ValueError(f"gNB only supports integrity algorithm 'nia2', got '{a}'")
        for a in ciph_algos:
            if a not in {"nea2", "nea0"}:
                raise ValueError(f"gNB only supports ciphering algorithms 'nea2', 'nea0', got '{a}'")

        self.cell_id = cell_id
        self.clock = clock
        self.pci = pci
        self.ip = ip
        self.xn_server = None
        self.reject_mode = reject_mode
        self.reject_wait_time_s = reject_wait_time_s
        self.trace_callback = trace_callback
        self.run_id = run_id or str(uuid.uuid4())
        self.n2_client = n2_client
        self.send_callback = send_callback
        self.air_client = air_client
        self.bi = bi
        self.require_ciphering = require_ciphering
        self.auto_capability_enquiry = auto_capability_enquiry
        self.eps_fallback_mode = eps_fallback_mode
        self.redirect_earfcn = redirect_earfcn
        self.target_enb_pci = target_enb_pci
        self.world = world
        self.auto_mdt = auto_mdt
        self.mdt_logging_interval = mdt_logging_interval
        self.mdt_logging_duration = mdt_logging_duration
        self.mdt_reports: List[Dict[str, Any]] = []
        self.configured_integ_algos: List[str] = list(integ_algos)
        self.configured_ciph_algos: List[str] = list(ciph_algos)
        self.nr_arfcn = nr_arfcn
        self.auto_meas_config = auto_meas_config
        if default_meas_config is not None:
            self.default_meas_config = default_meas_config
        else:
            from emu5g.rrc.nr_rrc_dcch import build_meas_config
            self.default_meas_config = build_meas_config(event_type="eventA3", a3_offset_db=2, time_to_trigger="ms40")

        if self.air_client is not None:
            self.air_client.on_message_callback = self._handle_air_message

        if self.n2_client is not None:
            self.n2_client.dl_nas_callback = self.send_dl_information_transfer
            self.n2_client.initial_context_setup_callback = self.handle_initial_context_setup_request
            self.n2_client.paging_callback = self.handle_paging

        self._next_rnti: int = 10
        self.ue_contexts: Dict[int, Dict[str, Any]] = {}
        self.measurement_reports: List[Dict[str, Any]] = []
        self.xn_peers: Dict[int, Any] = {}
        self.handover_history: List[Dict[str, Any]] = []
        self.amf_handler: Optional[Callable[[bytes], Optional[bytes]]] = None
        self.inactive_ue_contexts: Dict[int, Dict[str, Any]] = {}
        self.trace_collector: Optional[Any] = None
        if trace_callback:
            class _TraceCallbackAdapter:
                def __init__(self, cb):
                    self.cb = cb
                def write_event(self, ev):
                    try:
                        self.cb(ev)
                    except Exception:
                        pass
            self.trace_collector = _TraceCallbackAdapter(trace_callback)
        self.id_allocator_c_rnti = IdAllocator("c_rnti", start=0x4601, max_val=0xFFEF)
        self.id_allocator_short_irnti = IdAllocator("short_i_rnti", start=0x100001, max_val=0xFFFFFF)
        self.id_allocator_full_irnti = IdAllocator("full_i_rnti", start=0x1000000001, max_val=(1 << 40) - 1)
        self.inactivity_timeout_s = inactivity_timeout_s if inactivity_timeout_s is not None else 10.0
        self.auto_handover = True
        if self.n2_client is not None:
            self.n2_client.ue_context_release_command_callback = self.handle_ue_context_release_command
            self.n2_client.path_switch_ack_callback = self.handle_path_switch_ack
            self.n2_client.handover_command_callback = self.handle_n2_handover_command
            self.n2_client.handover_request_callback = self.handle_n2_handover_request
        self.pdu_controller = None
        self.nas_uplink_queue: list = []
        self._stopped: bool = False

    def stop(self) -> None:
        """Cancel all active inactivity timers to prevent leaks after shutdown."""
        self._stopped = True
        for ctx in list(self.ue_contexts.values()):
            handle = ctx.get("inactivity_timer_handle")
            if handle:
                try:
                    if self.clock and hasattr(self.clock, "cancel"):
                        self.clock.cancel(handle)
                    elif hasattr(handle, "cancel"):
                        handle.cancel()
                except Exception:
                    pass
                ctx["inactivity_timer_handle"] = None

    def _reset_inactivity_timer(self, c_rnti: int) -> None:
        if self._stopped or self.inactivity_timeout_s is None or self.inactivity_timeout_s <= 0:
            return
        ctx = self.ue_contexts.get(c_rnti)
        if not ctx:
            return
        handle = ctx.get("inactivity_timer_handle")
        if handle:
            try:
                if self.clock and hasattr(self.clock, "cancel"):
                    self.clock.cancel(handle)
                elif hasattr(handle, "cancel"):
                    handle.cancel()
            except Exception:
                pass
            ctx["inactivity_timer_handle"] = None

        if self.clock and hasattr(self.clock, "call_later"):
            delay_ms = int(self.inactivity_timeout_s * 1000)

            def _on_timeout() -> None:
                if self._stopped:
                    return
                if c_rnti in self.ue_contexts:
                    logger.info(
                        "gNB %s: Inactivity timer expired for C-RNTI 0x%04x (%.1f s)",
                        self.cell_id,
                        c_rnti,
                        self.inactivity_timeout_s,
                    )
                    coro = self.trigger_inactivity_release(c_rnti)
                    loop = getattr(self.n2_client, "_loop", None)
                    if loop and loop.is_running():
                        try:
                            asyncio.run_coroutine_threadsafe(coro, loop)
                        except RuntimeError:
                            coro.close()
                    else:
                        try:
                            asyncio.get_running_loop().create_task(coro)
                        except RuntimeError:
                            coro.close()

            ctx["inactivity_timer_handle"] = self.clock.call_later(delay_ms, _on_timeout)

    def _emit_trace_event(self, ev: Dict[str, Any]) -> None:
        if self.trace_callback:
            try:
                self.trace_callback(ev)
            except Exception as e:
                logger.warning(f"gNB {self.cell_id}: trace_callback error: {e}")
        if getattr(self, "trace_collector", None):
            try:
                self.trace_collector.write_event(ev)
            except Exception as e:
                logger.warning(f"gNB {self.cell_id}: trace_collector error: {e}")

    def handle_incoming_message(self, msg: dict) -> Any:
        return self._handle_air_message(msg)

    def _handle_air_message(self, msg: dict) -> None:
        """Process messages received over AirClient from Air medium."""
        c_rnti = msg.get("c_rnti")
        if c_rnti and c_rnti in self.ue_contexts:
            self._reset_inactivity_timer(c_rnti)
        mtype = msg.get("msg_type")
        if mtype == "PRACH_MSG1":
            rar = self._handle_msg1(msg)
            self._send_over_air(rar)
        elif mtype == "MSG3_RRC_SETUP_REQ":
            msg4 = self.handle_msg3(msg)
            if msg4:
                self._send_over_air(msg4)
        elif mtype == "UL_DCCH_MESSAGE":
            self.handle_ul_dcch(msg)
        elif mtype == "UL_DRB_MESSAGE":
            if getattr(self, "pdu_controller", None):
                self.pdu_controller.handle_ul_drb_air_message(msg)

    def _send_over_air(self, msg: Dict[str, Any]) -> None:
        """Gửi bản tin qua Air; không có air_client thì raise thay vì bỏ lặng lẽ."""
        if self.air_client is None:
            raise ConnectionError(f"gNB {self.cell_id}: no air_client; cannot send {msg.get('msg_type')}")
        c_rnti = msg.get("c_rnti")
        if c_rnti and c_rnti in self.ue_contexts:
            self._reset_inactivity_timer(c_rnti)
        self.air_client.send(msg)

    def _allocate_rnti(self) -> int:
        rnti = self._next_rnti
        self._next_rnti = (self._next_rnti % 65534) + 1
        return rnti

    def _handle_msg1(self, msg: Dict[str, Any]) -> Dict[str, Any]:
        """Handle incoming PRACH Msg1 from UE and return RAR Msg2.
        
        Assigns a new TC-RNTI.
        """
        tc_rnti = self._allocate_rnti()
        preamble = msg.get("preamble_index", 23)
        slot = msg.get("slot", 0)
        bi = self.bi
        if bi is None:
            bi = 2
            try:
                import yaml
                with open("radio_config.yaml", "r", encoding="utf-8") as f:
                    cfg = yaml.safe_load(f) or {}
                    cells = cfg.get("cells", {})
                    if self.cell_id in cells:
                        bi = cells[self.cell_id].get("rach", {}).get("backoff_indicator", 2)
            except Exception:
                pass
        return {
            "msg_type": "RAR_MSG2",
            "source_id": self.cell_id,
            "cell_id": self.cell_id,
            "pci": self.pci,
            "tc_rnti": tc_rnti,
            "rapid": preamble,
            "slot": slot,
            "timing_advance": 0,
            "bi": bi,
        }

    def handle_msg3(self, msg: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Handle incoming Msg3 (RRCSetupRequest).
        
        Validates untrusted input, decodes PDU, and returns Msg4 (RRCSetup or RRCReject).
        """
        raw_hex = msg.get("raw_hex")
        if not raw_hex or not isinstance(raw_hex, str):
            logger.warning(f"gNB {self.cell_id}: Missing raw_hex in Msg3; discarding")
            return None

        try:
            msg3_bytes = unhexlify(raw_hex)
        except Exception as e:
            logger.warning(f"gNB {self.cell_id}: Malformed hex in Msg3: {e}; discarding")
            return None

        decoded = None
        is_resume = False
        is_reestablishment = False
        try:
            decoded = decode_rrc_setup_request(msg3_bytes)
        except Exception:
            try:
                decoded = decode_rrc_resume_request(msg3_bytes)
                is_resume = True
            except Exception:
                try:
                    decoded = decode_rrc_reestablishment_request(msg3_bytes)
                    is_reestablishment = True
                except Exception as e:
                    logger.warning(f"gNB {self.cell_id}: Failed to decode Msg3 UPER: {e}; discarding")
                    return None

        now_ms = self.clock.now_ms() if self.clock else 0
        tc_rnti = msg.get("tc_rnti")
        if tc_rnti is None:
            tc_rnti = self._allocate_rnti()

        ue_id = msg.get("ue_id", f"ue_{tc_rnti}")

        # TS 38.321 §5.1.5: With each TC-RNTI, gNB accepts only the first decodable Msg3,
        # binds it as Contention Resolution Identity, and drops subsequent Msg3 on same TC-RNTI
        if tc_rnti is not None and tc_rnti in self.ue_contexts:
            existing_ue = self.ue_contexts[tc_rnti].get("ue_id")
            logger.warning(
                f"gNB {self.cell_id}: TC-RNTI 0x{tc_rnti:04x} already allocated to {existing_ue}; "
                f"dropping duplicate/contending Msg3 from {ue_id}"
            )
            return None

        # If gNB is in reject mode, respond with RRCReject
        if self.reject_mode:
            rej_bytes = encode_rrc_reject(wait_time_s=self.reject_wait_time_s)
            logger.info(
                f"gNB {self.cell_id}: Rejecting RRCSetupRequest from {ue_id} (waitTime={self.reject_wait_time_s}s)"
            )
            if self.trace_callback:
                ev_rej = make_trace_event(
                    run_id=self.run_id,
                    ts_sim_ms=now_ms,
                    src=f"gNB#{self.pci}",
                    dst=f"UE#{ue_id}",
                    iface="Uu",
                    proto="nr-rrc",
                    channel="nr-rrc.dl.ccch",
                    name="RRCReject",
                    kind="msg",
                    raw_hex=rej_bytes.hex(),
                )
                self.trace_callback(ev_rej)

            return {
                "msg_type": "MSG4_RRC_REJECT",
                "source_id": self.cell_id,
                "cell_id": self.cell_id,
                "pci": self.pci,
                "tc_rnti": tc_rnti,
                "raw_hex": rej_bytes.hex(),
                "wait_time_s": self.reject_wait_time_s,
            }

        if is_reestablishment:
            source_c_rnti = decoded.get("c_rnti")
            source_pci = decoded.get("phys_cell_id")
            short_mac_i = decoded.get("short_mac_i")
            cause = decoded.get("reestablishment_cause", "otherFailure")

            ctx = self.ue_contexts.get(source_c_rnti)
            if not ctx:
                for c_cand, cand_ctx in self.ue_contexts.items():
                    if cand_ctx.get("c_rnti") == source_c_rnti or cand_ctx.get("tc_rnti") == source_c_rnti:
                        ctx = cand_ctx
                        break

            if not ctx:
                logger.warning(
                    f"gNB {self.cell_id}: Unknown C-RNTI 0x{source_c_rnti:04x} in RRCReestablishmentRequest; rejecting"
                )
                rej_bytes = encode_rrc_reject(wait_time_s=self.reject_wait_time_s)
                return {
                    "msg_type": "MSG4_RRC_REJECT",
                    "source_id": self.cell_id,
                    "cell_id": self.cell_id,
                    "pci": self.pci,
                    "tc_rnti": tc_rnti,
                    "raw_hex": rej_bytes.hex(),
                    "wait_time_s": self.reject_wait_time_s,
                }

            k_rrc_int = ctx.get("k_rrc_int", b"\x00" * 16)
            valid_mac = verify_short_mac_i(k_rrc_int, source_pci, self.cell_id, source_c_rnti, short_mac_i)
            if not valid_mac:
                logger.warning(
                    f"gNB {self.cell_id}: Invalid shortMAC-I 0x{short_mac_i:04x} for C-RNTI 0x{source_c_rnti:04x}; rejecting"
                )
                rej_bytes = encode_rrc_reject(wait_time_s=self.reject_wait_time_s)
                return {
                    "msg_type": "MSG4_RRC_REJECT",
                    "source_id": self.cell_id,
                    "cell_id": self.cell_id,
                    "pci": self.pci,
                    "tc_rnti": tc_rnti,
                    "raw_hex": rej_bytes.hex(),
                    "wait_time_s": self.reject_wait_time_s,
                }

            ce_bytes = build_contention_resolution_ce(msg3_bytes)
            ncc = (ctx.get("ncc", 0) + 1) % 8
            ctx["ncc"] = ncc
            reestab_bytes = encode_rrc_reestablishment(ncc=ncc, rrc_trans_id=0)
            mac_dl_sch = build_mac_dl_sch_pdu(ce_bytes, reestab_bytes)

            nr_arfcn = getattr(self, "nr_arfcn", 600000)
            k_gnb_star = derive_k_gnb_star(ctx.get("k_gnb", b"\x00" * 32), self.pci, nr_arfcn)
            ctx["k_gnb"] = k_gnb_star
            ctx["k_rrc_enc"] = derive_k_rrc_enc(k_gnb_star, 2)
            ctx["k_rrc_int"] = derive_k_rrc_int(k_gnb_star, 2)
            ctx["k_up_enc"] = derive_k_up_enc(k_gnb_star, 2)
            ctx["k_up_int"] = derive_k_up_int(k_gnb_star, 2)

            srb1_pdcp = PdcpEntity(rb_id=1, is_srb=True, entity_side="gnb")
            srb1_pdcp.set_security(
                key_int=ctx["k_rrc_int"],
                key_enc=ctx["k_rrc_enc"],
                enable_integrity=True,
                enable_ciphering=True,
                enable_tx_ciphering=True,
                enable_rx_ciphering=True,
            )
            ctx["srb1_pdcp"] = srb1_pdcp

            new_c_rnti = tc_rnti
            ctx["c_rnti"] = new_c_rnti
            ctx["tc_rnti"] = tc_rnti
            ctx["state"] = "RRC_CONNECTED"
            ctx["reestablishment_in_progress"] = True

            if self.n2_client:
                ran_id = self.n2_client.c_rnti_to_ran_id.get(source_c_rnti)
                if ran_id is not None:
                    self.n2_client.c_rnti_to_ran_id[new_c_rnti] = ran_id
                    self.n2_client.ran_id_to_c_rnti[ran_id] = new_c_rnti

            if source_c_rnti != new_c_rnti and source_c_rnti in self.ue_contexts:
                self.ue_contexts.pop(source_c_rnti, None)
            self.ue_contexts[new_c_rnti] = ctx

            if self.trace_callback:
                ev_res = make_trace_event(
                    run_id=self.run_id,
                    ts_sim_ms=now_ms,
                    src=f"gNB#{self.pci}",
                    dst=f"UE#{ctx.get('ue_id')}",
                    iface="Uu",
                    proto="nr-rrc",
                    channel="nr-rrc.dl.dcch",
                    name="RRCReestablishment",
                    kind="msg",
                    raw_hex=reestab_bytes.hex(),
                    tc_rnti=tc_rnti,
                )
                self.trace_callback(ev_res)

            logger.info(
                f"gNB {self.cell_id}: RRCReestablishment sent to UE {ctx.get('ue_id')} (old C-RNTI=0x{source_c_rnti:04x}, new C-RNTI=0x{new_c_rnti:04x}, NCC={ncc})"
            )

            return {
                "msg_type": "MSG4_RRC_REESTABLISHMENT",
                "source_id": self.cell_id,
                "cell_id": self.cell_id,
                "pci": self.pci,
                "tc_rnti": tc_rnti,
                "raw_hex": reestab_bytes.hex(),
                "mac_pdu": mac_dl_sch.hex(),
                "mac_ce": {
                    "type": "UE_CONTENTION_RESOLUTION_IDENTITY",
                    "raw_hex": ce_bytes.hex(),
                },
                "contention_resolution_id": ce_bytes.hex(),
            }

        if is_resume:
            short_irnti = decoded.get("short_i_rnti")
            resume_mac_i = decoded.get("resume_mac_i")
            resume_cause = decoded.get("resume_cause", "mo-Data")

            ctx = self.inactive_ue_contexts.get(short_irnti)
            if not ctx:
                logger.warning(f"gNB {self.cell_id}: Unknown shortI-RNTI 0x{short_irnti:06x} in RRCResumeRequest; rejecting")
                rej_bytes = encode_rrc_reject(wait_time_s=self.reject_wait_time_s)
                return {
                    "msg_type": "MSG4_RRC_REJECT",
                    "source_id": self.cell_id,
                    "cell_id": self.cell_id,
                    "pci": self.pci,
                    "tc_rnti": tc_rnti,
                    "raw_hex": rej_bytes.hex(),
                    "wait_time_s": self.reject_wait_time_s,
                }

            k_rrc_int = ctx.get("k_rrc_int")
            stored_c_rnti = ctx.get("c_rnti", 0)
            valid_mac = verify_resume_mac_i(k_rrc_int, self.pci, self.cell_id, stored_c_rnti, resume_mac_i)
            if not valid_mac:
                logger.warning(f"gNB {self.cell_id}: Invalid resumeMAC-I {resume_mac_i:#x}; rejecting resume")
                rej_bytes = encode_rrc_reject(wait_time_s=self.reject_wait_time_s)
                return {
                    "msg_type": "MSG4_RRC_REJECT",
                    "source_id": self.cell_id,
                    "cell_id": self.cell_id,
                    "pci": self.pci,
                    "tc_rnti": tc_rnti,
                    "raw_hex": rej_bytes.hex(),
                    "wait_time_s": self.reject_wait_time_s,
                }

            # TS 33.501 Annex A.11: Horizontal key derivation
            k_gnb = ctx.get("k_gnb")
            k_gnb_star = derive_k_gnb_star(k_gnb, self.pci, getattr(self, 'nr_arfcn', 600000))
            ctx["k_gnb"] = k_gnb_star

            ctx["k_rrc_enc"] = derive_k_rrc_enc(k_gnb_star, 2)
            ctx["k_rrc_int"] = derive_k_rrc_int(k_gnb_star, 2)
            ctx["k_up_enc"] = derive_k_up_enc(k_gnb_star, 2)
            ctx["k_up_int"] = derive_k_up_int(k_gnb_star, 2)

            srb1_pdcp = ctx.get("srb1_pdcp")
            if srb1_pdcp:
                srb1_pdcp.tx_count = 0
                srb1_pdcp.rx_count = 0
                srb1_pdcp.last_rx_count = -1
                srb1_pdcp._received_counts.clear()
                srb1_pdcp.set_security(
                    key_int=ctx["k_rrc_int"],
                    key_enc=ctx["k_rrc_enc"],
                    enable_integrity=True,
                    enable_ciphering=True,
                    enable_tx_ciphering=True,
                    enable_rx_ciphering=True,
                )

            ce_bytes = build_contention_resolution_ce(msg3_bytes)
            if resume_cause == "rna-Update":
                new_short = self.id_allocator_short_irnti.allocate()
                new_full = self.id_allocator_full_irnti.allocate()
                new_sc = {
                    "short_i_rnti": new_short,
                    "full_i_rnti": new_full,
                    "ran_paging_cycle": "rf32",
                    "t380": "min30",
                    "next_hop_chaining_count": 0,
                    "cell_id": self.cell_id,
                }
                rel_bytes = encode_rrc_release(tx_id=1, suspend_config=new_sc)
                mac_dl_sch = build_mac_dl_sch_pdu(ce_bytes, rel_bytes)
                ctx["short_i_rnti"] = new_short
                ctx["full_i_rnti"] = new_full
                self.inactive_ue_contexts.pop(short_irnti, None)
                self.inactive_ue_contexts[new_short] = ctx
                return {
                    "msg_type": "MSG4_RRC_RESUME",
                    "source_id": self.cell_id,
                    "cell_id": self.cell_id,
                    "pci": self.pci,
                    "tc_rnti": tc_rnti,
                    "raw_hex": rel_bytes.hex(),
                    "mac_pdu": mac_dl_sch.hex(),
                    "mac_ce": {
                        "type": "UE_CONTENTION_RESOLUTION_IDENTITY",
                        "raw_hex": ce_bytes.hex(),
                    },
                    "contention_resolution_id": ce_bytes.hex(),
                }

            resume_bytes = encode_rrc_resume(tx_id=1)
            mac_dl_sch = build_mac_dl_sch_pdu(ce_bytes, resume_bytes)
            new_c_rnti = tc_rnti
            ctx["c_rnti"] = new_c_rnti
            ctx["tc_rnti"] = tc_rnti
            ctx["state"] = "RRC_CONNECTED"
            self.ue_contexts[new_c_rnti] = ctx
            self.inactive_ue_contexts.pop(short_irnti, None)

            if self.trace_callback:
                ev_res = make_trace_event(
                    run_id=self.run_id,
                    ts_sim_ms=now_ms,
                    src=f"gNB#{self.pci}",
                    dst=f"UE#{ctx.get('ue_id')}",
                    iface="Uu",
                    proto="nr-rrc",
                    channel="nr-rrc.dl.dcch",
                    name="RRCResume",
                    kind="msg",
                    raw_hex=resume_bytes.hex(),
                    tc_rnti=tc_rnti,
                )
                self.trace_callback(ev_res)

            return {
                "msg_type": "MSG4_RRC_RESUME",
                "source_id": self.cell_id,
                "cell_id": self.cell_id,
                "pci": self.pci,
                "tc_rnti": tc_rnti,
                "raw_hex": resume_bytes.hex(),
                "mac_pdu": mac_dl_sch.hex(),
                "mac_ce": {
                    "type": "UE_CONTENTION_RESOLUTION_IDENTITY",
                    "raw_hex": ce_bytes.hex(),
                },
                "contention_resolution_id": ce_bytes.hex(),
            }

        # Successful RRC Setup path:
        # Extract 48-bit MAC CE Contention Resolution Identity
        ce_bytes = build_contention_resolution_ce(msg3_bytes)
        setup_bytes = encode_rrc_setup(tx_id=1, srb_id=1, cell_group_id=0)
        mac_dl_sch_pdu = build_mac_dl_sch_pdu(ce_bytes, setup_bytes)

        # Allocate and store UE context
        c_rnti = tc_rnti
        srb1_pdcp = PdcpEntity(rb_id=1, is_srb=True, entity_side="gnb")
        self.ue_contexts[c_rnti] = {
            "c_rnti": c_rnti,
            "tc_rnti": tc_rnti,
            "ue_id": ue_id,
            "random_value": decoded.get("random_value"),
            "establishment_cause": decoded.get("establishment_cause"),
            "srb1_pdcp": srb1_pdcp,
            "state": "RRC_CONNECTED",
            "created_sim_ms": now_ms,
        }

        logger.info(
            f"gNB {self.cell_id}: RRCSetup granted to {ue_id} (C-RNTI=0x{c_rnti:04x}, rand={decoded.get('random_value')})"
        )
        self._reset_inactivity_timer(c_rnti)

        if self.trace_callback:
            # Emit single Msg4 MAC PDU DL-SCH event (LCID 62 CE + LCID 0 CCCH RRCSetup)
            ev_msg4 = make_trace_event(
                run_id=self.run_id,
                ts_sim_ms=now_ms,
                src=f"gNB#{self.pci}",
                dst=f"UE#{ue_id}",
                iface="Uu",
                proto="mac-nr",
                name="UE Contention Resolution Identity",
                kind="msg",
                raw_hex=mac_dl_sch_pdu.hex(),
                tc_rnti=tc_rnti,
            )
            self.trace_callback(ev_msg4)

        return {
            "msg_type": "MSG4_RRC_SETUP",
            "source_id": self.cell_id,
            "cell_id": self.cell_id,
            "pci": self.pci,
            "tc_rnti": tc_rnti,
            "raw_hex": setup_bytes.hex(),
            "mac_pdu": mac_dl_sch_pdu.hex(),
            "mac_ce": {
                "type": "UE_CONTENTION_RESOLUTION_IDENTITY",
                "raw_hex": ce_bytes.hex(),
            },
            "contention_resolution_id": ce_bytes.hex(),
        }

    def send_dl_information_transfer(self, c_rnti: int, nas_pdu: bytes) -> Optional[bytes]:
        """Transmit DLInformationTransfer carrying dedicated NAS over SRB2 or SRB1 (TS 38.331 §5.3.7.2, §6.2.2)."""
        ctx = self.ue_contexts.get(c_rnti)
        if not ctx:
            logger.warning(f"gNB {self.cell_id}: send_dl_information_transfer for unknown C-RNTI 0x{c_rnti:04x}")
            return None

        if self.air_client is None:
            raise ConnectionError(f"gNB {self.cell_id}: no air_client; cannot send DLInformationTransfer")

        # TS 38.331 §6.2.2: Signalling radio bearer: SRB2 or SRB1 (only if SRB2 not established yet)
        if ctx.get("srb2_pdcp") is not None:
            active_pdcp = ctx["srb2_pdcp"]
            srb_id = 2
        elif ctx.get("srb1_pdcp") is not None:
            active_pdcp = ctx["srb1_pdcp"]
            srb_id = 1
        else:
            active_pdcp = None
            srb_id = 1

        rrc_pdu = encode_dl_information_transfer(dedicated_nas_bytes=nas_pdu)
        pdcp_pdu = active_pdcp.send(rrc_pdu) if active_pdcp else rrc_pdu

        now_ms = self.clock.now_ms() if self.clock else 0
        if self.trace_callback:
            ev = make_trace_event(
                run_id=self.run_id,
                ts_sim_ms=now_ms,
                src=f"gNB#{self.pci}",
                dst=f"UE#{c_rnti}",
                iface="Uu",
                proto="nr-rrc",
                channel="nr-rrc.dl.dcch",
                name="DLInformationTransfer",
                kind="msg",
                raw_hex=rrc_pdu.hex(),
                plain_hex=rrc_pdu.hex(),
            )
            self.trace_callback(ev)

        msg = {
            "msg_type": "DL_DCCH_MESSAGE",
            "ue_id": ctx.get("ue_id"),
            "c_rnti": c_rnti,
            "pci": self.pci,
            "channel": "nr-rrc.dl.dcch",
            "pdcp_pdu": pdcp_pdu.hex(),
        }
        if srb_id != 1:
            msg["srb_id"] = srb_id
        self._send_over_air(msg)

        return pdcp_pdu

    def handle_initial_context_setup_request(self, c_rnti: int, msg: Dict[str, Any]) -> None:
        """Handle incoming NGAP InitialContextSetupRequest from AMF (TS 38.413 §8.3.1).

        1. Extracts K_gNB, AllowedNSSAI, and UESecurityCapabilities.
        2. Selects ciphering and integrity algorithms:
           - Requires encryption if require_ciphering is True (no NEA0 allowed).
           - Derives K_RRCint and K_RRCenc (TS 33.501 Annex A.8).
        3. Configures SRB1 PDCP integrity protection (ciphering remains inactive for SMC).
        4. Transmits RRC SecurityModeCommand over SRB1 (protected by integrity only, NOT ciphered).
        5. Activates DL ciphering on SRB1 PDCP after transmission.
        6. Retains optional NAS-PDU (not sent yet in T2.4; Registration Accept sent in T2.5b).
        """
        ctx = self.ue_contexts.get(c_rnti)
        if not ctx:
            logger.warning(f"gNB {self.cell_id}: No UE context for C-RNTI=0x{c_rnti:04x}; cannot process InitialContextSetupRequest")
            return

        named_ies = msg.get("named_ies", {})
        k_gnb = named_ies.get("security_key")
        if not k_gnb or not isinstance(k_gnb, (bytes, bytearray)) or len(k_gnb) != 32:
            logger.warning(f"gNB {self.cell_id}: Invalid or missing SecurityKey in InitialContextSetupRequest")
            return

        # Store optional NAS-PDU if present (gNB retains it; forwarded later in T2.5b)
        ctx["initial_context_setup_received"] = True
        ctx["k_gnb"] = k_gnb
        if named_ies.get("amf_ue_ngap_id") is not None:
            ctx["amf_ue_ngap_id"] = named_ies["amf_ue_ngap_id"]
        if named_ies.get("nas_pdu"):
            ctx["nas_pdu"] = named_ies["nas_pdu"]
        if named_ies.get("sessions"):
            ctx["pending_pdu_session_setup_msg"] = msg
        if named_ies.get("pdu_session_resource_setup_list_cxt_req"):
            ctx["pending_pdu_session_setup_list"] = named_ies["pdu_session_resource_setup_list_cxt_req"]

        # Algorithm selection
        ue_sec_cap = named_ies.get("ue_security_capabilities", {})
        nr_enc_tuple = ue_sec_cap.get("nRencryptionAlgorithms", (0x0000, 16))
        nr_int_tuple = ue_sec_cap.get("nRintegrityProtectionAlgorithms", (0x0000, 16))
        nr_enc_val = nr_enc_tuple[0] if isinstance(nr_enc_tuple, tuple) else nr_enc_tuple
        nr_int_val = nr_int_tuple[0] if isinstance(nr_int_tuple, tuple) else nr_int_tuple

        # Integrity algorithm selection from configured list intersecting UE capabilities (TS 33.501 §6.7.3.0)
        selected_integ = None
        alg_id_int = None
        for algo in self.configured_integ_algos:
            if algo == "nia2" and (nr_int_val & 0x4000):
                selected_integ, alg_id_int = "nia2", 2
                break

        if not selected_integ:
            logger.warning(f"gNB {self.cell_id}: No supported integrity algorithm matched UE capabilities; cannot activate AS security")
            return

        # Ciphering algorithm selection from configured list intersecting UE capabilities
        ciph_candidates = [a for a in self.configured_ciph_algos if not (self.require_ciphering and a == "nea0")]
        selected_ciph = None
        alg_id_enc = None
        for algo in ciph_candidates:
            if algo == "nea2" and (nr_enc_val & 0x4000):
                selected_ciph, alg_id_enc = "nea2", 2
                break
            elif algo == "nea0" and not self.require_ciphering:
                selected_ciph, alg_id_enc = "nea0", 0
                break

        if not selected_ciph:
            logger.warning(f"gNB {self.cell_id}: No supported ciphering algorithm matched UE capabilities; cannot activate AS security")
            return

        # Key derivation per TS 33.501 Annex A.8
        k_rrc_int = derive_k_rrc_int(k_gnb, algorithm_id=alg_id_int)
        k_rrc_enc = derive_k_rrc_enc(k_gnb, algorithm_id=alg_id_enc)

        ctx["k_rrc_int"] = k_rrc_int
        ctx["k_rrc_enc"] = k_rrc_enc
        ctx["as_ciph_algo"] = selected_ciph
        ctx["as_integ_algo"] = selected_integ

        # Configure SRB1 PDCP with integrity protection (ciphering remains disabled for SMC)
        srb1_pdcp: PdcpEntity = ctx["srb1_pdcp"]
        srb1_pdcp.set_security(
            key_int=k_rrc_int,
            key_enc=k_rrc_enc,
            enable_integrity=True,
            enable_ciphering=False,
            enable_tx_ciphering=False,
            enable_rx_ciphering=False,
        )

        # Build and send RRC SecurityModeCommand
        ctx["smc_pending"] = True
        ctx["smc_tx_id"] = 1
        smc_rrc = encode_rrc_security_mode_command(
            tx_id=1,
            ciphering_algorithm=selected_ciph,
            integrity_algorithm=selected_integ,
        )
        pdcp_pdu = srb1_pdcp.send(smc_rrc)

        # TS 38.331 §5.3.4.2: Enable DL ciphering on SRB1 immediately after generating SecurityModeCommand PDU
        # (must activate before transmitting over air to prevent race with subsequent DL PDUs per Review 36 §5.1)
        srb1_pdcp.tx_ciphering_enabled = True

        now_ms = self.clock.now_ms() if self.clock else 0
        if self.trace_callback:
            ev = make_trace_event(
                run_id=self.run_id,
                ts_sim_ms=now_ms,
                src=f"gNB#{self.pci}",
                dst=f"UE#{c_rnti}",
                iface="Uu",
                proto="nr-rrc",
                channel="nr-rrc.dl.dcch",
                name="SecurityModeCommand",
                kind="msg",
                raw_hex=smc_rrc.hex(),
                plain_hex=smc_rrc.hex(),
            )
            self.trace_callback(ev)

        self._send_over_air({
            "msg_type": "DL_DCCH_MESSAGE",
            "ue_id": ctx.get("ue_id"),
            "c_rnti": c_rnti,
            "pci": self.pci,
            "channel": "nr-rrc.dl.dcch",
            "pdcp_pdu": pdcp_pdu.hex(),
        })

        logger.info(
            f"gNB {self.cell_id}: Sent SecurityModeCommand to C-RNTI=0x{c_rnti:04x} "
            f"(ciph={selected_ciph}, integ={selected_integ}). DL ciphering activated."
        )

    def send_ue_capability_enquiry(
        self,
        c_rnti: int,
        tx_id: int = 1,
        rat_types: Optional[List[str]] = None,
    ) -> bytes:
        """Transmit UECapabilityEnquiry over SRB1 (DL-DCCH) (TS 38.331 §5.6.1).
        
        Requires AS security activation prior to transmission (§5.6.1.1).
        """
        ctx = self.ue_contexts.get(c_rnti)
        if not ctx:
            raise KeyError(f"gNB {self.cell_id}: No UE context for C-RNTI=0x{c_rnti:04x}")

        if not ctx.get("as_security_active"):
            logger.error(
                f"gNB {self.cell_id}: Cannot send UECapabilityEnquiry before AS security activation for C-RNTI 0x{c_rnti:04x}"
            )
            raise RuntimeError("Cannot send UECapabilityEnquiry before AS security activation")

        srb1_pdcp: Optional[PdcpEntity] = ctx.get("srb1_pdcp")
        if not srb1_pdcp:
            raise RuntimeError(f"gNB {self.cell_id}: Missing SRB1 PDCP entity for C-RNTI 0x{c_rnti:04x}")

        if rat_types is None:
            rat_types = ["nr", "eutra-nr", "eutra"]

        enquiry_rrc = encode_rrc_ue_capability_enquiry(tx_id=tx_id, rat_types=rat_types)
        pdcp_pdu = srb1_pdcp.send(enquiry_rrc)

        ctx["capability_enquiry_pending"] = True
        ctx["capability_enquiry_tx_id"] = tx_id

        now_ms = self.clock.now_ms() if self.clock else 0
        if self.trace_callback:
            ev = make_trace_event(
                run_id=self.run_id,
                ts_sim_ms=now_ms,
                src=f"gNB#{self.pci}",
                dst=f"UE#{c_rnti}",
                iface="Uu",
                proto="nr-rrc",
                channel="nr-rrc.dl.dcch",
                name="UECapabilityEnquiry",
                kind="msg",
                raw_hex=enquiry_rrc.hex(),
                plain_hex=enquiry_rrc.hex(),
            )
            self.trace_callback(ev)

        self._send_over_air({
            "msg_type": "DL_DCCH_MESSAGE",
            "ue_id": ctx.get("ue_id"),
            "c_rnti": c_rnti,
            "pci": self.pci,
            "channel": "nr-rrc.dl.dcch",
            "pdcp_pdu": pdcp_pdu.hex(),
        })

        logger.info(
            f"gNB {self.cell_id}: Sent UECapabilityEnquiry to C-RNTI=0x{c_rnti:04x} (tx_id={tx_id}, rat_types={rat_types})"
        )
        return enquiry_rrc

    def handle_paging(self, s_tmsi: int, named_ies: Optional[Dict[str, Any]] = None) -> None:
        """Handle incoming NGAP Paging from AMF (TS 38.413 §8.5.1, TS 38.304 §7.1)."""
        from emu5g.rrc.nr_rrc_pcch import encode_rrc_paging
        paging_bytes = encode_rrc_paging(s_tmsi)
        paging_frame = (s_tmsi % 1024) % 128
        msg = {
            "msg_type": "PCCH_PAGING",
            "source_id": self.cell_id,
            "cell_id": self.cell_id,
            "pci": self.pci,
            "channel": "nr-rrc.pcch",
            "paging_frame": paging_frame,
            "s_tmsi": s_tmsi,
            "payload": paging_bytes.hex() if isinstance(paging_bytes, (bytes, bytearray)) else paging_bytes,
        }
        self._send_over_air(msg)
        now_ms = self.clock.now_ms() if self.clock else 0
        if self.trace_callback:
            ev = make_trace_event(
                run_id=self.run_id,
                ts_sim_ms=now_ms,
                src=f"gNB#{self.pci}",
                dst="Broadcast",
                iface="Uu",
                proto="nr-rrc",
                channel="nr-rrc.pcch",
                name="Paging",
                kind="msg",
                raw_hex=paging_bytes.hex() if isinstance(paging_bytes, (bytes, bytearray)) else paging_bytes,
                plain_hex=paging_bytes.hex() if isinstance(paging_bytes, (bytes, bytearray)) else paging_bytes,
            )
            self.trace_callback(ev)

    def send_logged_measurement_configuration(
        self,
        c_rnti: int,
        logging_interval: str = "ms1280",
        logging_duration: str = "min10",
    ) -> Optional[bytes]:
        """Send LoggedMeasurementConfiguration-r16 over SRB1 (TS 38.331 5.3.5, 6.2.2)."""
        ctx = self.ue_contexts.get(c_rnti)
        if not ctx:
            logger.warning(f"gNB {self.cell_id}: send_logged_measurement_configuration unknown C-RNTI {c_rnti}")
            return None
        if not ctx.get("as_security_active"):
            raise RuntimeError("Cannot send LoggedMeasurementConfiguration before AS security activation")
        active_pdcp = ctx.get("srb1_pdcp")
        rrc_pdu = encode_logged_measurement_configuration(
            logging_interval=logging_interval,
            logging_duration=logging_duration,
        )
        pdcp_pdu = active_pdcp.send(rrc_pdu) if active_pdcp else rrc_pdu
        now_ms = self.clock.now_ms() if self.clock else 0
        if self.trace_callback:
            self.trace_callback({
                "proto": "nr-rrc",
                "channel": "nr-rrc.dl.dcch",
                "src": f"gnb{self.cell_id}",
                "dst": ctx.get("ue_id", "ue1"),
                "raw_hex": rrc_pdu.hex(),
                "ts_sim_ms": now_ms,
                "name": "LoggedMeasurementConfiguration",
                "rrc_type": "dl-dcch",
            })
        if self.air_client:
            self._send_over_air({
                "msg_type": "DL_DCCH_MESSAGE",
                "pci": self.pci,
                "c_rnti": c_rnti,
                "ue_id": ctx.get("ue_id"),
                "srb_id": 1,
                "pdcp_pdu": pdcp_pdu.hex(),
            })
        return rrc_pdu

    def send_ue_information_request(
        self,
        c_rnti: int,
        tx_id: int = 1,
        log_meas_report_req: bool = True,
    ) -> Optional[bytes]:
        """Send UEInformationRequest-r16 over SRB1 (TS 38.331 5.3.10, 6.2.2)."""
        ctx = self.ue_contexts.get(c_rnti)
        if not ctx:
            logger.warning(f"gNB {self.cell_id}: send_ue_information_request unknown C-RNTI {c_rnti}")
            return None
        if not ctx.get("as_security_active"):
            raise RuntimeError("Cannot send UEInformationRequest before AS security activation")
        active_pdcp = ctx.get("srb1_pdcp")
        rrc_pdu = encode_ue_information_request(
            tx_id=tx_id,
            log_meas_report_req=log_meas_report_req,
        )
        pdcp_pdu = active_pdcp.send(rrc_pdu) if active_pdcp else rrc_pdu
        now_ms = self.clock.now_ms() if self.clock else 0
        if self.trace_callback:
            self.trace_callback({
                "proto": "nr-rrc",
                "channel": "nr-rrc.dl.dcch",
                "src": f"gnb{self.cell_id}",
                "dst": ctx.get("ue_id", "ue1"),
                "raw_hex": rrc_pdu.hex(),
                "ts_sim_ms": now_ms,
                "name": "UEInformationRequest",
                "rrc_type": "dl-dcch",
            })
        if self.air_client:
            self._send_over_air({
                "msg_type": "DL_DCCH_MESSAGE",
                "pci": self.pci,
                "c_rnti": c_rnti,
                "ue_id": ctx.get("ue_id"),
                "srb_id": 1,
                "pdcp_pdu": pdcp_pdu.hex(),
            })
        return rrc_pdu

    def send_rrc_reconfiguration(
        self,
        c_rnti: int,
        tx_id: int = 1,
        srb_id: int = 2,
        dedicated_nas_list: Optional[List[bytes]] = None,
        drb_id: Optional[int] = None,
        pdu_session_id: Optional[int] = None,
        qfi_list: Optional[List[int]] = None,
        meas_config: Optional[Dict[str, Any]] = None,
        drb_to_release_list: Optional[List[int]] = None,
    ) -> bytes:
        """Transmit RRCReconfiguration over SRB1 (DL-DCCH) (TS 38.331 §5.3.5).
        
        Configures SRB2 (BEARER = 1, COUNT = 0) and delivers dedicated NAS messages (e.g. Registration Accept),
        and optionally DRB1 (BEARER = 2) for active PDU sessions.
        """
        ctx = self.ue_contexts.get(c_rnti)
        if not ctx:
            raise KeyError(f"gNB {self.cell_id}: No UE context for C-RNTI=0x{c_rnti:04x}")

        if not ctx.get("as_security_active"):
            logger.error(
                f"gNB {self.cell_id}: Cannot send RRCReconfiguration before AS security activation for C-RNTI 0x{c_rnti:04x}"
            )
            raise RuntimeError("Cannot send RRCReconfiguration before AS security activation")

        srb1_pdcp: Optional[PdcpEntity] = ctx.get("srb1_pdcp")
        if not srb1_pdcp:
            raise RuntimeError(f"gNB {self.cell_id}: Missing SRB1 PDCP entity for C-RNTI 0x{c_rnti:04x}")

        # Setup SRB2 PDCP entity on gNB
        if srb_id == 2 and "srb2_pdcp" not in ctx:
            srb2_pdcp = PdcpEntity(rb_id=2, is_srb=True, entity_side="gnb")
            srb2_pdcp.set_security(
                key_int=ctx.get("k_rrc_int"),
                key_enc=ctx.get("k_rrc_enc"),
                enable_integrity=True,
                enable_ciphering=True,
                enable_tx_ciphering=True,
                enable_rx_ciphering=True,
            )
            ctx["srb2_pdcp"] = srb2_pdcp

        # Setup DRB1 PDCP entity on gNB
        drb_key = f"drb{drb_id}_pdcp" if drb_id is not None else "drb1_pdcp"
        if drb_id is not None and drb_key not in ctx:
            drb1_pdcp = PdcpEntity(rb_id=drb_id + 2, is_srb=False, entity_side="gnb")
            k_gnb = ctx.get("k_gnb")
            if k_gnb:
                k_up_enc = derive_k_up_enc(k_gnb)
                k_up_int = derive_k_up_int(k_gnb)
                drb1_pdcp.set_security(
                    key_int=k_up_int,
                    key_enc=k_up_enc,
                    enable_integrity=True,
                    enable_ciphering=True,
                )
            ctx[drb_key] = drb1_pdcp

        if meas_config is None and getattr(self, "auto_meas_config", False):
            meas_config = self.default_meas_config
        reconf_rrc = encode_rrc_reconfiguration(
            tx_id=tx_id,
            srb_id=srb_id,
            dedicated_nas_list=dedicated_nas_list,
            drb_id=drb_id,
            pdu_session_id=pdu_session_id,
            qfi_list=qfi_list,
            meas_config=meas_config,
            drb_to_release_list=drb_to_release_list,
        )
        pdcp_pdu = srb1_pdcp.send(reconf_rrc)

        ctx["reconfiguration_pending"] = True
        ctx["reconfiguration_tx_id"] = tx_id

        now_ms = self.clock.now_ms() if self.clock else 0
        if self.trace_callback:
            ev = make_trace_event(
                run_id=self.run_id,
                ts_sim_ms=now_ms,
                src=f"gNB#{self.pci}",
                dst=f"UE#{c_rnti}",
                iface="Uu",
                proto="nr-rrc",
                channel="nr-rrc.dl.dcch",
                name="RRCReconfiguration",
                kind="msg",
                raw_hex=reconf_rrc.hex(),
                plain_hex=reconf_rrc.hex(),
            )
            self.trace_callback(ev)

        self._send_over_air({
            "msg_type": "DL_DCCH_MESSAGE",
            "ue_id": ctx.get("ue_id"),
            "c_rnti": c_rnti,
            "pci": self.pci,
            "channel": "nr-rrc.dl.dcch",
            "pdcp_pdu": pdcp_pdu.hex(),
        })

        logger.info(
            f"gNB {self.cell_id}: Sent RRCReconfiguration to C-RNTI=0x{c_rnti:04x} "
            f"(tx_id={tx_id}, srb_id={srb_id}, dedicated_nas={len(dedicated_nas_list) if dedicated_nas_list else 0})"
        )
        return reconf_rrc

    def handle_ul_dcch(self, msg: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Process incoming UL-DCCH message (e.g. RRCSetupComplete) from UE over SRB1.
        
        Untrusted payload validation:
        - Defensively inspects PDU size and hex formatting.
        - Passes through gNB PDCP entity for SRB1 if PDCP PDU is present.
        - Decodes RRCSetupComplete and extracts dedicatedNAS-Message.
        - Discards oversized NAS PDU (> 9000 bytes) with WARNING.
        - Enqueues extracted NAS PDU into nas_uplink_queue for AMF (Task T2.1).
        """
        c_rnti = msg.get("c_rnti")
        if c_rnti is None or c_rnti not in self.ue_contexts:
            logger.warning(f"gNB {self.cell_id}: Received UL-DCCH with unknown C-RNTI: {c_rnti}; discarding")
            return None

        ctx = self.ue_contexts[c_rnti]
        # Air ghi ue_id theo thực thể gửi; UL-DCCH mang C-RNTI của UE khác thì bỏ
        ctx_ue_id = ctx.get("ue_id")
        if ctx_ue_id is None or msg.get("ue_id") != ctx_ue_id:
            logger.warning(
                f"gNB {self.cell_id}: UL-DCCH ue_id {msg.get('ue_id')!r} does not own C-RNTI {c_rnti} "
                f"(context ue_id {ctx_ue_id!r}); discarding"
            )
            return None
        srb1_pdcp: Optional[PdcpEntity] = ctx.get("srb1_pdcp")

        # Extract PDU bytes
        pdcp_hex = msg.get("pdcp_pdu")
        if not pdcp_hex or not isinstance(pdcp_hex, str):
            logger.warning(f"gNB {self.cell_id}: Missing or invalid pdcp_pdu in UL-DCCH from C-RNTI {c_rnti}; discarding")
            return None

        try:
            pdcp_bytes = unhexlify(pdcp_hex)
        except Exception as e:
            logger.warning(f"gNB {self.cell_id}: Malformed PDCP PDU in UL-DCCH: {e}; discarding")
            return None

        if len(pdcp_bytes) > 65600:
            logger.warning(f"gNB {self.cell_id}: UL-DCCH PDCP PDU exceeds 65600 bytes; discarding")
            return None

        rrc_bytes: Optional[bytes] = None
        srb_id = msg.get("srb_id", 1)
        if srb_id == 2:
            target_pdcp = ctx.get("srb2_pdcp")
            if not target_pdcp:
                logger.warning(f"gNB {self.cell_id}: Received UL-DCCH on SRB2 for C-RNTI {c_rnti} but SRB2 not established; discarding")
                return None
        else:
            target_pdcp = srb1_pdcp

        if target_pdcp:
            try:
                rrc_bytes = target_pdcp.receive(pdcp_bytes)
            except PdcpIntegrityError as pie:
                # TS 38.331 §5.3.4.3: SecurityModeFailure is transmitted unprotected (MAC-I = 0)
                # Check if this PDU is an unprotected SecurityModeFailure during pending SMC
                if ctx.get("smc_pending") and len(pdcp_bytes) >= 6:
                    rx_mac_i = pdcp_bytes[-4:]
                    candidate_payload = pdcp_bytes[2:-4]
                    try:
                        decoded_fail = decode_rrc_security_mode_failure(candidate_payload)
                    except Exception:
                        decoded_fail = None
                    if (
                        decoded_fail
                        and decoded_fail.get("tx_id") == ctx.get("smc_tx_id", 1)
                        and rx_mac_i == b"\x00\x00\x00\x00"
                    ):
                        header = pdcp_bytes[:2]
                        sn = struct.unpack(">H", header)[0] & 0x0FFF
                        rx_count = srb1_pdcp._compute_rx_count(sn)
                        srb1_pdcp.last_rx_count = rx_count
                        srb1_pdcp._received_counts.add(rx_count)
                        if len(srb1_pdcp._received_counts) > 2048:
                            srb1_pdcp._received_counts.clear()
                        rrc_bytes = candidate_payload
                    else:
                        logger.warning(f"gNB {self.cell_id}: PDCP integrity error during SMC pending: {pie}; discarding")
                        return None
                else:
                    logger.warning(f"gNB {self.cell_id}: PDCP integrity error: {pie}; discarding")
                    return None
            except Exception as e:
                logger.warning(f"gNB {self.cell_id}: PDCP receive error: {e}; discarding")
                return None
        else:
            rrc_bytes = pdcp_bytes

        if not rrc_bytes:
            logger.warning(f"gNB {self.cell_id}: Empty UL-DCCH payload from C-RNTI {c_rnti}; discarding")
            return None

        if len(rrc_bytes) > 65536:
            logger.warning(f"gNB {self.cell_id}: UL-DCCH RRC PDU exceeds 65536 bytes ({len(rrc_bytes)}); discarding")
            return None

        # 1. Try decoding as RRCSetupComplete
        try:
            decoded = decode_rrc_setup_complete(rrc_bytes)
            dedicated_nas = decoded.get("dedicated_nas_bytes", b"")
            if len(dedicated_nas) > 9000:
                logger.warning(f"gNB {self.cell_id}: dedicatedNAS-Message exceeds 9000 bytes ({len(dedicated_nas)}); discarding")
                return None

            ctx["rrc_setup_complete"] = decoded
            ctx["dedicated_nas_bytes"] = dedicated_nas
            nas_entry = {
                "c_rnti": c_rnti,
                "ue_id": ctx_ue_id,
                "selected_plmn_id": decoded.get("selected_plmn_id", 1),
                "nas_pdu": dedicated_nas,
                "registered_amf": decoded.get("registered_amf"),
                "s_tmsi": decoded.get("s_tmsi"),
            }
            self.nas_uplink_queue.append(nas_entry)

            logger.info(
                f"gNB {self.cell_id}: Received RRCSetupComplete from C-RNTI=0x{c_rnti:04x}, "
                f"queued NAS PDU ({len(dedicated_nas)} bytes) for AMF"
            )

            if decoded.get("log_meas_available"):
                logger.info(
                    f"gNB {self.cell_id}: logMeasAvailable indicated by C-RNTI=0x{c_rnti:04x}; "
                    "deferring UEInformationRequest until AS SecurityModeComplete (TS 38.331 5.3.10)"
                )
                ctx["log_meas_available"] = True
                ctx["pending_log_meas_retrieval"] = True

            # If connected to AMF via N2, dispatch InitialUEMessage (TS 38.413 §8.6.1)
            if self.n2_client and dedicated_nas:
                loop = getattr(self.n2_client, "_loop", None)
                coro = self.n2_client.send_initial_ue_message(
                    c_rnti=c_rnti,
                    nas_pdu=dedicated_nas,
                    establishment_cause=ctx.get("establishment_cause", "mo-Signalling"),
                    fiveg_s_tmsi=decoded.get("s_tmsi"),
                )
                if loop and loop.is_running():
                    fut = asyncio.run_coroutine_threadsafe(coro, loop)
                    def _log_err(f):
                        try:
                            f.result()
                        except Exception as e:
                            logger.error(f"gNB {self.cell_id}: Error dispatching N2 InitialUEMessage: {e}", exc_info=True)
                    fut.add_done_callback(_log_err)
                else:
                    try:
                        asyncio.get_running_loop().create_task(coro)
                    except RuntimeError:
                        logger.error(
                            f"gNB {self.cell_id}: no running event loop for N2 InitialUEMessage; dropping message for C-RNTI {c_rnti}"
                        )
                        coro.close()

            return {
                "status": "OK",
                "c_rnti": c_rnti,
                "selected_plmn_id": decoded.get("selected_plmn_id"),
                "dedicated_nas": dedicated_nas,
            }
        except Exception:
            pass

        # 1b. Try decoding as RRCResumeComplete
        try:
            decoded_rc = decode_rrc_resume_complete(rrc_bytes)
            logger.info(f"gNB {self.cell_id}: Received RRCResumeComplete from C-RNTI=0x{c_rnti:04x}")
            ctx["rrc_state"] = "RRC_CONNECTED"
            ctx["resume_completed"] = True
            return {
                "status": "OK",
                "c_rnti": c_rnti,
                "message_type": "rrcResumeComplete",
            }
        except Exception:
            pass

        # 1c. Try decoding as RRCReestablishmentComplete
        try:
            decoded_rec = decode_rrc_reestablishment_complete(rrc_bytes)
            logger.info(f"gNB {self.cell_id}: Received RRCReestablishmentComplete from C-RNTI=0x{c_rnti:04x}")
            ctx["rrc_state"] = "RRC_CONNECTED"
            ctx["state"] = "RRC_CONNECTED"
            ctx["reestablishment_completed"] = True
            ctx["reestablishment_in_progress"] = False
            return {
                "status": "OK",
                "c_rnti": c_rnti,
                "message_type": "rrcReestablishmentComplete",
            }
        except Exception:
            pass

        # 2. Try decoding as SecurityModeComplete
        try:
            decoded_smc_comp = decode_rrc_security_mode_complete(rrc_bytes)
            if ctx.get("smc_pending") and decoded_smc_comp.get("tx_id") == ctx.get("smc_tx_id", 1):
                logger.info(f"gNB {self.cell_id}: Received SecurityModeComplete from C-RNTI=0x{c_rnti:04x}")
                ctx["smc_pending"] = False
                ctx["as_security_active"] = True
                # TS 38.331 §5.3.4.3: Activate UL deciphering on SRB1 PDCP after verifying Complete
                srb1_pdcp.rx_ciphering_enabled = True
                if ctx.pop("pending_log_meas_retrieval", False):
                    self.send_ue_information_request(c_rnti, log_meas_report_req=True)
                if self.auto_capability_enquiry:
                    self.send_ue_capability_enquiry(c_rnti)
                elif ctx.get("pending_pdu_session_setup_msg") and getattr(self, "pdu_controller", None):
                    pdu_msg = ctx.pop("pending_pdu_session_setup_msg")
                    self.pdu_controller.handle_pdu_session_resource_setup_request(c_rnti, pdu_msg)
                elif ctx.get("pending_pdu_session_setup_list") and not ctx.get("reconfiguration_sent"):
                    ctx["reconfiguration_sent"] = True
                    pdu_list = ctx.get("pending_pdu_session_setup_list") or []
                    drb_id = 1 if pdu_list else None
                    psi = pdu_list[0].get("pdu_session_id", 1) if pdu_list else None
                    nas_list = [ctx["nas_pdu"]] if ctx.get("nas_pdu") else None
                    meas_cfg = self.default_meas_config if getattr(self, "auto_meas_config", False) else None
                    self.send_rrc_reconfiguration(
                        c_rnti=c_rnti,
                        tx_id=1,
                        srb_id=2,
                        dedicated_nas_list=nas_list,
                        drb_id=drb_id,
                        pdu_session_id=psi,
                        meas_config=meas_cfg,
                    )
                return {
                    "status": "OK",
                    "c_rnti": c_rnti,
                    "message_type": "securityModeComplete",
                }
            else:
                logger.warning(
                    f"gNB {self.cell_id}: Received unexpected SecurityModeComplete "
                    f"(smc_pending={ctx.get('smc_pending')}, tx_id={decoded_smc_comp.get('tx_id')}); discarding"
                )
                return None
        except Exception:
            pass

        # 3. Try decoding as SecurityModeFailure
        try:
            decoded_smc_fail = decode_rrc_security_mode_failure(rrc_bytes)
            if ctx.get("smc_pending") and decoded_smc_fail.get("tx_id") == ctx.get("smc_tx_id", 1):
                logger.warning(f"gNB {self.cell_id}: Received SecurityModeFailure from C-RNTI=0x{c_rnti:04x}")
                ctx["as_security_failed"] = True
                ctx["smc_pending"] = False
                ctx["as_security_active"] = False
                if srb1_pdcp:
                    srb1_pdcp.set_security(
                        key_int=None,
                        key_enc=None,
                        enable_integrity=False,
                        enable_ciphering=False,
                        enable_tx_ciphering=False,
                        enable_rx_ciphering=False,
                    )
                return {
                    "status": "FAILURE",
                    "c_rnti": c_rnti,
                    "message_type": "securityModeFailure",
                }
            else:
                logger.warning(
                    f"gNB {self.cell_id}: Received unexpected SecurityModeFailure "
                    f"(smc_pending={ctx.get('smc_pending')}); discarding"
                )
                return None
        except Exception:
            pass

        # 4. Try decoding as UECapabilityInformation
        try:
            if len(rrc_bytes) > 65536:
                logger.warning(
                    f"gNB {self.cell_id}: UECapabilityInformation exceeds 64 KiB ({len(rrc_bytes)}); discarding"
                )
                return None
            decoded_cap = decode_rrc_ue_capability_information(rrc_bytes)
            if not ctx.get("as_security_active"):
                logger.warning(
                    f"gNB {self.cell_id}: Received UECapabilityInformation before AS security active; discarding"
                )
                return None
            if not ctx.get("capability_enquiry_pending") or decoded_cap.get("tx_id") != ctx.get("capability_enquiry_tx_id"):
                logger.warning(
                    f"gNB {self.cell_id}: Received unexpected UECapabilityInformation "
                    f"(pending={ctx.get('capability_enquiry_pending')}, tx_id={decoded_cap.get('tx_id')}); discarding"
                )
                return None
            containers = decoded_cap.get("containers", [])
            logger.info(
                f"gNB {self.cell_id}: Received UECapabilityInformation from C-RNTI=0x{c_rnti:04x} with {len(containers)} containers"
            )
            internode_bytes = encode_ue_radio_access_capability_information(containers)
            ctx["ue_radio_capability"] = internode_bytes
            ctx["ue_capability_containers"] = containers
            ctx["capability_completed"] = True
            ctx["capability_enquiry_pending"] = False

            if self.n2_client:
                loop = getattr(self.n2_client, "_loop", None)
                coro = self.n2_client.send_ue_radio_capability_info_indication(
                    c_rnti=c_rnti,
                    ue_radio_capability=internode_bytes,
                )
                if loop and loop.is_running():
                    fut = asyncio.run_coroutine_threadsafe(coro, loop)
                    def _log_err(f):
                        try:
                            f.result()
                        except Exception as e:
                            logger.error(f"gNB {self.cell_id}: Error dispatching N2 InitialUEMessage: {e}", exc_info=True)
                    fut.add_done_callback(_log_err)
                else:
                    try:
                        asyncio.get_running_loop().create_task(coro)
                    except RuntimeError:
                        logger.error(
                            f"gNB {self.cell_id}: no running event loop for N2 UERadioCapabilityInfoIndication; dropping message"
                        )
                        coro.close()

            if ctx.get("pending_pdu_session_setup_msg") and getattr(self, "pdu_controller", None):
                pdu_msg = ctx.pop("pending_pdu_session_setup_msg")
                self.pdu_controller.handle_pdu_session_resource_setup_request(c_rnti, pdu_msg)
            elif ctx.get("nas_pdu") and not ctx.get("reconfiguration_sent"):
                ctx["reconfiguration_sent"] = True
                pdu_list = ctx.get("pending_pdu_session_setup_list") or []
                drb_id = 1 if pdu_list else None
                psi = pdu_list[0].get("pdu_session_id", 1) if pdu_list else None
                meas_cfg = self.default_meas_config if getattr(self, "auto_meas_config", False) else None
                self.send_rrc_reconfiguration(
                    c_rnti=c_rnti,
                    tx_id=1,
                    srb_id=2,
                    dedicated_nas_list=[ctx["nas_pdu"]],
                    drb_id=drb_id,
                    pdu_session_id=psi,
                    meas_config=meas_cfg,
                )

            return {
                "status": "OK",
                "c_rnti": c_rnti,
                "message_type": "ueCapabilityInformation",
                "containers": containers,
            }
        except Exception:
            pass

        # 5. Try decoding as RRCReconfigurationComplete
        try:
            decoded_reconf_comp = decode_rrc_reconfiguration_complete(rrc_bytes)
            is_ho_prep = ctx.get("handover_state") == "PREPARED"
            if (ctx.get("reconfiguration_pending") and decoded_reconf_comp.get("tx_id") == ctx.get("reconfiguration_tx_id", 1)) or is_ho_prep:
                logger.info(f"gNB {self.cell_id}: Received RRCReconfigurationComplete from C-RNTI=0x{c_rnti:04x}")
                ctx["reconfiguration_pending"] = False
                ctx["reconfiguration_completed"] = True
                if (
                    getattr(self, "auto_mdt", False)
                    and not ctx.get("mdt_configured")
                    and not ctx.get("log_meas_available")
                    and ctx.get("as_security_active")
                ):
                    ctx["mdt_configured"] = True
                    from emu5g.rrc.nr_rrc_dcch import build_meas_config
                    mdt_cfg = build_meas_config(
                        meas_id=2,
                        event_type="eventA1",
                        thresh1_dbm=-120.0,
                        time_to_trigger="ms0",
                    )
                    self.send_rrc_reconfiguration(
                        c_rnti=c_rnti,
                        tx_id=2,
                        srb_id=2,
                        meas_config=mdt_cfg,
                    )

                if is_ho_prep:
                    ctx["handover_state"] = "COMPLETED"
                    logger.info(f"gNB {self.cell_id}: Handover completed for C-RNTI=0x{c_rnti:04x}")
                    buffered = ctx.pop("forwarded_dl_packets", [])
                    for pkt in buffered:
                        self._send_dl_data_to_ue(c_rnti, pkt)
                    if ctx.get("handover_type") == "N2":
                        self.initiate_n2_handover_notify(c_rnti)
                    else:
                        self.initiate_path_switch(c_rnti)

                # TS 38.413 §8.3.1.2: Transmit InitialContextSetupResponse to AMF
                if self.n2_client:
                    loop = getattr(self.n2_client, "_loop", None)
                    coro = self.n2_client.send_initial_context_setup_response(c_rnti)
                    if loop and loop.is_running():
                        asyncio.run_coroutine_threadsafe(coro, loop)
                    else:
                        try:
                            asyncio.get_running_loop().create_task(coro)
                        except RuntimeError:
                            logger.error(
                                f"gNB {self.cell_id}: no running event loop for N2 InitialContextSetupResponse"
                            )
                            coro.close()

                if getattr(self, "pdu_controller", None):
                    coro_pdu = self.pdu_controller.handle_rrc_reconfiguration_complete(c_rnti)
                    loop = getattr(self.n2_client, "_loop", None) if self.n2_client else None
                    if loop and loop.is_running():
                        asyncio.run_coroutine_threadsafe(coro_pdu, loop)
                    else:
                        try:
                            asyncio.get_running_loop().create_task(coro_pdu)
                        except RuntimeError:
                            pass

                return {
                    "status": "OK",
                    "c_rnti": c_rnti,
                    "message_type": "rrcReconfigurationComplete",
                }
            else:
                logger.warning(
                    f"gNB {self.cell_id}: Received unexpected RRCReconfigurationComplete "
                    f"(pending={ctx.get('reconfiguration_pending')}, tx_id={decoded_reconf_comp.get('tx_id')}); discarding"
                )
                return None
        except Exception:
            pass

        # 7. Try decoding as MeasurementReport (TS 38.331 §5.5.5)
        try:
            decoded_meas = decode_measurement_report(rrc_bytes)
            if decoded_meas and decoded_meas.get("message_type") == "measurementReport":
                ctx["last_measurement_report"] = decoded_meas
                meas_entry = {
                    "c_rnti": c_rnti,
                    "ue_id": ctx_ue_id,
                    "report": decoded_meas,
                    "ts_sim_ms": self.clock.now_ms() if self.clock else 0,
                }
                self.measurement_reports.append(meas_entry)
                logger.info(
                    f"gNB {self.cell_id}: Received MeasurementReport from C-RNTI=0x{c_rnti:04x} "
                    f"(measId={decoded_meas.get('meas_id')}, serv_pci={decoded_meas.get('serv_cell', {}).get('pci')})"
                )
                loc_c = decoded_meas.get("location_coords")
                serv_c = decoded_meas.get("serv_cell", {})
                if loc_c and self.world and hasattr(self.world, "record_mdt_log"):
                    self.world.record_mdt_log(
                        x=loc_c[0],
                        y=loc_c[1],
                        rsrp=serv_c.get("rsrp_dbm", -85.0) or -85.0,
                        rsrq=serv_c.get("rsrq_db", -10.0) or -10.0,
                        timestamp=self.clock.now_ms() if self.clock else 0,
                        mdt_type="immediate",
                        ue_id=ctx_ue_id,
                    )
                meas_ev = make_trace_event(
                    run_id=self.run_id,
                    ts_sim_ms=self.clock.now_ms() if self.clock else 0,
                    src=format_node_name(ctx_ue_id or f"UE#{c_rnti}"),
                    dst=format_node_name(self.cell_id) or f"gNB#{self.pci}",
                    kind="msg",
                    name="MeasurementReport",
                    proto="nr-rrc",
                    iface="Uu",
                    channel="nr-rrc.ul.dcch",
                    raw_hex=rrc_bytes.hex(),
                    plain_hex=rrc_bytes.hex(),
                    ue=format_node_name(ctx_ue_id or f"UE#{c_rnti}"),
                )
                self._emit_trace_event(meas_ev)
                meas_id = decoded_meas.get("meas_id", 1)
                mdt_meas_ids = ctx.get("mdt_meas_ids", {2})
                if (
                    meas_id in mdt_meas_ids
                    and getattr(self, "auto_mdt", False)
                    and not ctx.get("logged_mdt_configured")
                    and ctx.get("as_security_active")
                ):
                    ctx["logged_mdt_configured"] = True
                    self.send_logged_measurement_configuration(
                        c_rnti=c_rnti,
                        logging_interval=self.mdt_logging_interval,
                        logging_duration=self.mdt_logging_duration,
                    )
                if getattr(self, "auto_handover", True) and meas_id not in mdt_meas_ids and not ctx.get("handover_in_progress"):
                    neigh_cells = decoded_meas.get("neigh_cells", [])
                    if neigh_cells:
                        best_neigh = max(neigh_cells, key=lambda c: c.get("rsrp_dbm") or -999)
                        target_pci = best_neigh.get("pci")
                        if target_pci and (target_pci in self.xn_peers or (getattr(self, "xn_server", None) and self.xn_server.has_peer(target_pci))):
                            logger.info(f"gNB {self.cell_id}: Triggering automatic Xn handover to target PCI {target_pci}")
                            if getattr(self, "xn_server", None) and self.xn_server.has_peer(target_pci):
                                loop = getattr(self.xn_server, "_loop", None)
                                if loop is None and getattr(self, "n2_client", None):
                                    loop = getattr(self.n2_client, "_loop", None)
                                if loop and loop.is_running():
                                    asyncio.run_coroutine_threadsafe(
                                        self.async_initiate_xn_handover(source_c_rnti=c_rnti, target_pci=target_pci),
                                        loop
                                    )
                                else:
                                    try:
                                        asyncio.get_running_loop().create_task(
                                            self.async_initiate_xn_handover(source_c_rnti=c_rnti, target_pci=target_pci)
                                        )
                                    except RuntimeError:
                                        self.initiate_xn_handover(source_c_rnti=c_rnti, target_pci=target_pci)
                            else:
                                self.initiate_xn_handover(source_c_rnti=c_rnti, target_pci=target_pci)
                        elif target_pci and getattr(self, "n2_client", None):
                            logger.info(f"gNB {self.cell_id}: No Xn peer for PCI {target_pci}; triggering automatic N2 handover via AMF")
                            self.initiate_n2_handover(source_c_rnti=c_rnti, target_pci=target_pci)

                return {
                    "status": "OK",
                    "c_rnti": c_rnti,
                    "message_type": "measurementReport",
                    "report": decoded_meas,
                }
        except Exception:
            pass

        # 3b. Try decoding as UEInformationResponse (Logged MDT report, TS 38.331 5.3.10)
        try:
            decoded_ue_info = decode_ue_information_response(rrc_bytes)
            if decoded_ue_info and decoded_ue_info.get("message_type") == "ueInformationResponse":
                rep_list = decoded_ue_info.get("log_meas_report", {}).get("log_meas_info_list", [])
                for item in rep_list:
                    self.mdt_reports.append(item)
                    if self.world and hasattr(self.world, "record_mdt_log"):
                        self.world.record_mdt_log(
                            x=item.get("x", 0.0),
                            y=item.get("y", 0.0),
                            rsrp=item.get("rsrp_dbm", -85.0),
                            rsrq=item.get("rsrq_db", -10.0),
                            timestamp=item.get("relative_timestamp_ms", 0),
                            mdt_type="logged",
                            ue_id=ctx_ue_id,
                        )
                logger.info(
                    f"gNB {self.cell_id}: Received UEInformationResponse with {len(rep_list)} logged records from C-RNTI=0x{c_rnti:04x}"
                )
                return {
                    "status": "OK",
                    "c_rnti": c_rnti,
                    "message_type": "ueInformationResponse",
                    "log_meas_count": len(rep_list),
                }
        except Exception:
            pass

        # 6. Try decoding as ULInformationTransfer
        try:
            decoded_ul = decode_ul_information_transfer(rrc_bytes)
            dedicated_nas = decoded_ul.get("dedicated_nas_bytes", b"")
            logger.info(
                f"gNB {self.cell_id}: Received ULInformationTransfer from C-RNTI=0x{c_rnti:04x} "
                f"({len(dedicated_nas)} bytes NAS)"
            )
            # If connected to AMF via N2, forward over UplinkNASTransport (TS 38.413 §8.6.3)
            if self.n2_client and dedicated_nas:
                loop = getattr(self.n2_client, "_loop", None)
                coro = self.n2_client.send_uplink_nas_transport(
                    c_rnti=c_rnti,
                    nas_pdu=dedicated_nas,
                )
                if loop and loop.is_running():
                    fut = asyncio.run_coroutine_threadsafe(coro, loop)
                    def _log_err(f):
                        try:
                            f.result()
                        except Exception as e:
                            logger.error(f"gNB {self.cell_id}: Error dispatching N2 InitialUEMessage: {e}", exc_info=True)
                    fut.add_done_callback(_log_err)
                else:
                    try:
                        asyncio.get_running_loop().create_task(coro)
                    except RuntimeError:
                        logger.error(
                            f"gNB {self.cell_id}: no running event loop for N2 UplinkNASTransport; dropping message for C-RNTI {c_rnti}"
                        )
                        coro.close()
            return {
                "status": "OK",
                "c_rnti": c_rnti,
                "dedicated_nas": dedicated_nas,
            }
        except Exception as e:
            logger.warning(f"gNB {self.cell_id}: Failed to decode UL-DCCH as RRCSetupComplete or ULInformationTransfer: {e}; discarding")
            return None


    def trigger_eps_fallback(self, c_rnti: int) -> None:
        """Trigger EPS Fallback (Redirection or Inter-RAT Handover) towards 4G EPC."""
        ctx = self.ue_contexts.get(c_rnti)
        if not ctx:
            return
        if self.eps_fallback_mode == "redirection":
            logger.info(f"gNB {self.cell_id}: Triggering EPS Fallback via RRCRelease Redirection (EARFCN={self.redirect_earfcn})")
            self.send_rrc_release(
                c_rnti=c_rnti,
                redirected_carrier_info={"eutra": {"earfcn": self.redirect_earfcn, "cn_type": "epc"}},
            )
        elif self.eps_fallback_mode == "handover" and self.n2_client:
            logger.info(f"gNB {self.cell_id}: Triggering EPS Fallback via Inter-RAT N2 Handover (target eNB PCI={self.target_enb_pci})")
            ctx["eps_fallback_ho"] = True
            loop = getattr(self.n2_client, "_loop", None)
            coro = self.n2_client.send_handover_required(
                c_rnti=c_rnti,
                target_pci=self.target_enb_pci,
                handover_type="fivegs-to-eps",
            )
            if loop and loop.is_running():
                asyncio.run_coroutine_threadsafe(coro, loop)
            else:
                try:
                    asyncio.get_running_loop().create_task(coro)
                except RuntimeError:
                    coro.close()

    def send_rrc_release(
        self,
        c_rnti: int,
        suspend_config: Optional[Dict[str, Any]] = None,
        tx_id: int = 1,
        redirected_carrier_info: Optional[Dict[str, Any]] = None,
    ) -> bytes:
        """Transmit DL-DCCH RRCRelease to UE (TS 38.331 §5.3.8)."""
        ctx = self.ue_contexts.get(c_rnti)
        if not ctx:
            raise KeyError(f"Unknown C-RNTI: {c_rnti:#x}")

        rrc_bytes = encode_rrc_release(tx_id=tx_id, suspend_config=suspend_config, redirected_carrier_info=redirected_carrier_info)
        srb1_pdcp: Optional[PdcpEntity] = ctx.get("srb1_pdcp")
        if srb1_pdcp:
            pdcp_pdu = srb1_pdcp.send(rrc_bytes)
        else:
            pdcp_pdu = rrc_bytes

        now_ms = self.clock.now_ms() if self.clock else 0
        ue_id = ctx.get("ue_id", f"ue_{c_rnti}")
        if self.trace_callback:
            self.trace_callback(make_trace_event(
                run_id=self.run_id,
                ts_sim_ms=now_ms,
                src=f"gNB#{self.pci}",
                dst=f"UE#{ue_id}",
                iface="Uu",
                proto="nr-rrc",
                channel="nr-rrc.dl.dcch",
                name="RRCRelease",
                kind="msg",
                raw_hex=rrc_bytes.hex(),
                c_rnti=c_rnti,
            ))

        if self.air_client:
            self.air_client.send({
                "msg_type": "DL_DCCH_MESSAGE",
                "ue_id": ctx.get("ue_id", f"ue_{c_rnti}"),
                "cell_id": self.cell_id,
                "pci": self.pci,
                "c_rnti": c_rnti,
                "channel": "nr-rrc.dl.dcch",
                "pdcp_pdu": pdcp_pdu.hex(),
            })
        return rrc_bytes

    def suspend_ue_context(self, c_rnti: int) -> Dict[str, Any]:
        """Transition connected UE to RRC_INACTIVE per TS 38.331 §5.3.8 (keeps N2/N3 intact)."""
        ctx = self.ue_contexts.get(c_rnti)
        if not ctx:
            raise KeyError(f"Unknown C-RNTI: {c_rnti:#x}")

        short_irnti = self.id_allocator_short_irnti.allocate()
        full_irnti = self.id_allocator_full_irnti.allocate()
        sc = {
            "short_i_rnti": short_irnti,
            "full_i_rnti": full_irnti,
            "ran_paging_cycle": "rf32",
            "t380": "min30",
            "next_hop_chaining_count": 0,
            "cell_id": self.cell_id,
        }
        self.send_rrc_release(c_rnti=c_rnti, suspend_config=sc)

        ctx["state"] = "RRC_INACTIVE"
        ctx["short_i_rnti"] = short_irnti
        ctx["full_i_rnti"] = full_irnti
        self.inactive_ue_contexts[short_irnti] = ctx
        self.ue_contexts.pop(c_rnti, None)
        logger.info(f"gNB {self.cell_id}: UE 0x{c_rnti:04x} suspended to RRC_INACTIVE with shortI-RNTI 0x{short_irnti:06x}")
        return sc

    def handle_ue_context_release_command(self, c_rnti: int, msg: Dict[str, Any]) -> None:
        """Handle NGAP UEContextReleaseCommand by releasing RRC and clearing context."""
        if c_rnti in self.ue_contexts:
            ctx = self.ue_contexts.get(c_rnti)
            handle = ctx.get("inactivity_timer_handle") if ctx else None
            if handle:
                try:
                    if self.clock and hasattr(self.clock, "cancel"):
                        self.clock.cancel(handle)
                    elif hasattr(handle, "cancel"):
                        handle.cancel()
                except Exception:
                    pass
            try:
                self.send_rrc_release(c_rnti=c_rnti, suspend_config=None)
            except Exception as e:
                logger.warning(f"gNB {self.cell_id}: Failed to send RRCRelease: {e}")
            self.ue_contexts.pop(c_rnti, None)
            logger.info(f"gNB {self.cell_id}: UEContextRelease complete for C-RNTI 0x{c_rnti:04x}, context deleted")

    async def trigger_inactivity_release(self, c_rnti: int) -> None:
        """Trigger NGAP UEContextReleaseRequest due to user inactivity (TS 23.502 §4.2.6)."""
        if self.n2_client:
            await self.n2_client.send_ue_context_release_request(
                c_rnti=c_rnti,
                cause=("radioNetwork", "user-inactivity"),
            )

    def register_xn_peer(self, peer_pci: int, peer_controller: Any) -> None:
        """Register a peer gNB for Xn communication."""
        self.xn_peers[peer_pci] = peer_controller

    async def async_initiate_xn_handover(
        self,
        source_c_rnti: int,
        target_pci: int,
    ) -> Dict[str, Any]:
        """Initiate Xn Handover over real Xn TCP socket."""
        ctx = self.ue_contexts.get(source_c_rnti)
        if not ctx:
            raise ValueError(f"Unknown source C-RNTI 0x{source_c_rnti:04x}")

        k_gnb = ctx.get("k_gnb", b"\x00" * 32)
        nr_arfcn = getattr(self, "nr_arfcn", 600000)
        k_gnb_star = derive_k_gnb_star(k_gnb, target_pci, nr_arfcn)
        amf_ue_id = ctx.get("amf_ue_ngap_id", 100)
        source_ue_id = source_c_rnti

        tun = None
        if getattr(self, "pdu_controller", None) and source_c_rnti in self.pdu_controller.tunnels:
            tun = self.pdu_controller.tunnels[source_c_rnti].get(1)
        upf_ip = tun.get("upf_ip", "127.0.0.7") if tun else "127.0.0.7"
        upf_teid_int = tun.get("ul_teid", 1) if tun else 1
        upf_teid_bytes = upf_teid_int.to_bytes(4, "big") if isinstance(upf_teid_int, int) else upf_teid_int

        ho_req_bytes = xnap_encode_handover_request(
            source_ue_id=source_ue_id,
            target_pci=target_pci,
            amf_ue_ngap_id=amf_ue_id,
            k_gnb_star=k_gnb_star,
            rrc_context=b"",
            pdu_session_id=ctx.get("pdu_session_id", 1),
            source_ip=self.ip or "127.0.0.2",
            upf_ip=upf_ip,
            upf_teid=upf_teid_bytes,
        )

        ack_bytes = await self.xn_server.send_handover_request(target_pci, ho_req_bytes)
        ack_dec = xnap_decode_handover_request_ack(ack_bytes)
        target_ue_id = ack_dec.get("target_ue_id")
        rrc_container = ack_dec.get("rrc_container", b"")

        ctx["handover_in_progress"] = True
        ctx["target_pci"] = target_pci
        ctx["target_c_rnti"] = target_ue_id

        srb1_pdcp = ctx.get("srb1_pdcp")
        enc_pdu = srb1_pdcp.send(rrc_container) if srb1_pdcp else rrc_container
        if self.air_client:
            self.air_client.send({
                "msg_type": "DL_DCCH_MESSAGE",
                "ue_id": ctx.get("ue_id", f"ue_{source_c_rnti}"),
                "pci": self.pci,
                "c_rnti": source_c_rnti,
                "channel": "nr-rrc.dl.dcch",
                "pdcp_pdu": enc_pdu.hex(),
                "target_pci": self.target_enb_pci,
            })

        res = {
            "source_c_rnti": source_c_rnti,
            "target_pci": target_pci,
            "target_c_rnti": target_ue_id,
            "handover_request_bytes": ho_req_bytes,
            "handover_request_ack_bytes": ack_bytes,
            "rrc_container": rrc_container,
        }
        self.handover_history.append(res)
        return res

    def initiate_xn_handover(
        self,
        source_c_rnti: int,
        target_pci: int,
        target_controller: Optional[Any] = None,
    ) -> Dict[str, Any]:
        if getattr(self, "xn_server", None) and self.xn_server.has_peer(target_pci):
            loop = getattr(self.xn_server, "_loop", None)
            if loop is None and getattr(self, "n2_client", None):
                loop = getattr(self.n2_client, "_loop", None)
            if loop and loop.is_running():
                asyncio.run_coroutine_threadsafe(
                    self.async_initiate_xn_handover(source_c_rnti, target_pci),
                    loop
                )
                return {"status": "TASK_CREATED"}
            try:
                loop = asyncio.get_running_loop()
                loop.create_task(self.async_initiate_xn_handover(source_c_rnti, target_pci))
                return {"status": "TASK_CREATED"}
            except RuntimeError:
                pass
        """Source gNB initiates Direct Xn Handover to Target gNB (TS 38.423 §9.1.1.1)."""
        ctx = self.ue_contexts.get(source_c_rnti)
        if not ctx:
            raise ValueError(f"Unknown source C-RNTI 0x{source_c_rnti:04x}")

        if target_controller is None:
            target_controller = self.xn_peers.get(target_pci)
        if not target_controller:
            raise ValueError(f"No target gNB controller available for target PCI {target_pci}")

        # TS 33.501 Annex A.11: Horizontal key derivation for Target gNB
        k_gnb = ctx.get("k_gnb", b"\x00" * 32)
        nr_arfcn = getattr(self, "nr_arfcn", 600000)
        k_gnb_star = derive_k_gnb_star(k_gnb, target_pci, nr_arfcn)

        amf_ue_id = ctx.get("amf_ue_ngap_id", 100)
        source_ue_id = source_c_rnti

        tun = None
        if getattr(self, "pdu_controller", None) and source_c_rnti in self.pdu_controller.tunnels:
            tun = self.pdu_controller.tunnels[source_c_rnti].get(1)
        upf_ip = tun.get("upf_ip", "127.0.0.7") if tun else "127.0.0.7"
        upf_teid_int = tun.get("ul_teid", 1) if tun else 1
        upf_teid_bytes = upf_teid_int.to_bytes(4, "big") if isinstance(upf_teid_int, int) else upf_teid_int

        ho_req_bytes = xnap_encode_handover_request(
            source_ue_id=source_ue_id,
            target_pci=target_pci,
            amf_ue_ngap_id=amf_ue_id,
            k_gnb_star=k_gnb_star,
            rrc_context=b"",
            pdu_session_id=ctx.get("pdu_session_id", 1),
            source_ip=self.ip or "127.0.0.2",
            upf_ip=upf_ip,
            upf_teid=upf_teid_bytes,
        )

        now_ms = self.clock.now_ms() if self.clock else 0
        target_ue_tag = format_node_name(ctx.get("ue_id") or f"UE#{source_c_rnti}")
        if getattr(self, 'trace_collector', None):
            self.trace_collector.write_event(
                make_trace_event(
                    run_id=self.run_id,
                    ts_sim_ms=now_ms,
                    src=format_node_name(self.cell_id) or "gNB#1",
                    dst=format_node_name(target_controller.cell_id) or "gNB#2",
                    kind="msg",
                    name="HandoverRequest",
                    proto="xnap",
                    iface="Xn",
                    raw_hex=ho_req_bytes.hex(),
                    plain_hex=ho_req_bytes.hex(),
                    ue=target_ue_tag,
                    l4={"src": f"{self.ip}:38422", "dst": f"{target_controller.ip}:38422", "ppid": 61},
                )
            )

        # Send over Xn to Target gNB
        ack_bytes = target_controller.handle_xn_handover_request(ho_req_bytes, source_controller=self)
        if getattr(self, 'trace_collector', None):
            self.trace_collector.write_event(
                make_trace_event(
                    run_id=self.run_id,
                    ts_sim_ms=self.clock.now_ms() if self.clock else 0,
                    src=format_node_name(target_controller.cell_id) or "gNB#2",
                    dst=format_node_name(self.cell_id) or "gNB#1",
                    kind="msg",
                    name="HandoverRequestAcknowledge",
                    proto="xnap",
                    iface="Xn",
                    raw_hex=ack_bytes.hex(),
                    plain_hex=ack_bytes.hex(),
                    ue=target_ue_tag,
                    l4={"src": f"{target_controller.ip}:38422", "dst": f"{self.ip}:38422", "ppid": 61},
                )
            )

        ack_dec = xnap_decode_handover_request_ack(ack_bytes)
        target_ue_id = ack_dec.get("target_ue_id")
        rrc_container = ack_dec.get("rrc_container", b"")

        # Mark source state as handover in progress
        ctx["handover_in_progress"] = True
        ctx["target_pci"] = target_pci
        ctx["target_c_rnti"] = target_ue_id
        ctx["target_controller"] = target_controller

        # Send RRCReconfiguration down to UE over Uu
        srb1_pdcp = ctx.get("srb1_pdcp")
        enc_pdu = srb1_pdcp.send(rrc_container) if srb1_pdcp else rrc_container
        if self.air_client:
            self.air_client.send({
                "msg_type": "DL_DCCH_MESSAGE",
                "ue_id": ctx.get("ue_id", f"ue_{source_c_rnti}"),
                "pci": self.pci,
                "c_rnti": source_c_rnti,
                "channel": "nr-rrc.dl.dcch",
                "pdcp_pdu": enc_pdu.hex(),
                "target_pci": getattr(self, "target_enb_pci", 2),
            })

        if getattr(self, 'trace_collector', None):
            self.trace_collector.write_event(
                make_trace_event(
                    run_id=self.run_id,
                    ts_sim_ms=self.clock.now_ms() if self.clock else 0,
                    src=format_node_name(self.cell_id) or "gNB#1",
                    dst=format_node_name(ctx.get("ue_id", f"UE#{source_c_rnti}")),
                    kind="msg",
                    name="RRCReconfiguration",
                    proto="nr-rrc",
                    channel="nr-rrc.dl.dcch",
                    raw_hex=rrc_container.hex(),
                    plain_hex=rrc_container.hex(),
                )
            )

        # Source sends SNStatusTransfer over Xn
        sn_bytes = encode_sn_status_transfer(
            source_ue_id=source_ue_id,
            target_ue_id=target_ue_id,
            drb_id=1,
            ul_sn=getattr(ctx.get("drb1_pdcp"), "rx_sn", 0) if ctx.get("drb1_pdcp") else 0,
            dl_sn=getattr(ctx.get("drb1_pdcp"), "tx_sn", 0) if ctx.get("drb1_pdcp") else 0,
        )
        if getattr(self, 'trace_collector', None):
            self.trace_collector.write_event(
                make_trace_event(
                    run_id=self.run_id,
                    ts_sim_ms=self.clock.now_ms() if self.clock else 0,
                    src=format_node_name(self.cell_id) or "gNB#1",
                    dst=format_node_name(target_controller.cell_id) or "gNB#2",
                    kind="msg",
                    name="SNStatusTransfer",
                    proto="xnap",
                    iface="Xn",
                    raw_hex=sn_bytes.hex(),
                    plain_hex=sn_bytes.hex(),
                    ue=target_ue_tag,
                    l4={"src": f"{self.ip}:38422", "dst": f"{target_controller.ip}:38422", "ppid": 61},
                )
            )
        target_controller.handle_xn_sn_status_transfer(sn_bytes)

        rec = {
            "source_c_rnti": source_c_rnti,
            "target_c_rnti": target_ue_id,
            "target_pci": target_pci,
            "k_gnb_star": k_gnb_star,
            "ho_req_bytes": ho_req_bytes,
            "ack_bytes": ack_bytes,
            "rrc_container": rrc_container,
            "sn_bytes": sn_bytes,
        }
        self.handover_history.append(rec)
        return rec

    def handle_xn_handover_request(self, req_bytes: bytes, source_controller: Optional[Any] = None) -> bytes:
        """Target gNB handles HandoverRequest, allocates C-RNTI, prepares RRC container (TS 38.423 §9.1.1.1)."""
        req = xnap_decode_handover_request(req_bytes)
        source_ue_id = req.get("source_ue_id")
        target_c_rnti = self.id_allocator_c_rnti.allocate()
        k_star = req.get("k_gnb_star", b"\x00" * 32)

        k_rrc_enc = derive_k_rrc_enc(k_star, 2)
        k_rrc_int = derive_k_rrc_int(k_star, 2)
        k_up_enc = derive_k_up_enc(k_star, 2)
        k_up_int = derive_k_up_int(k_star, 2)

        # Target SRB1 entity with derived AS keys
        srb1_pdcp = PdcpEntity(rb_id=1, is_srb=True, entity_side="gnb")
        srb1_pdcp.set_security(
            key_int=k_rrc_int,
            key_enc=k_rrc_enc,
            enable_integrity=True,
            enable_ciphering=True,
            enable_tx_ciphering=True,
            enable_rx_ciphering=True,
        )
        srb2_pdcp = PdcpEntity(rb_id=2, is_srb=True, entity_side="gnb")
        srb2_pdcp.set_security(
            key_int=k_rrc_int,
            key_enc=k_rrc_enc,
            enable_integrity=True,
            enable_ciphering=True,
            enable_tx_ciphering=True,
            enable_rx_ciphering=True,
        )
        srb2_pdcp = PdcpEntity(rb_id=2, is_srb=True, entity_side="gnb")
        srb2_pdcp.set_security(
            key_int=k_rrc_int,
            key_enc=k_rrc_enc,
            enable_integrity=True,
            enable_ciphering=True,
            enable_tx_ciphering=True,
            enable_rx_ciphering=True,
        )

        ue_id = req.get("ue_id")
        if not ue_id and source_controller and source_ue_id in source_controller.ue_contexts:
            ue_id = source_controller.ue_contexts[source_ue_id].get("ue_id")
        if not ue_id:
            ue_id = "ue1"

        amf_ue_id_val = req.get("amf_ue_ngap_id", 1)
        if getattr(self, "n2_client", None):
            self.n2_client.c_rnti_to_ran_id[target_c_rnti] = target_c_rnti
            self.n2_client.ran_id_to_c_rnti[target_c_rnti] = target_c_rnti
            self.n2_client.ran_id_to_amf_id[target_c_rnti] = amf_ue_id_val
            self.n2_client.amf_id_to_ran_id[amf_ue_id_val] = target_c_rnti

        self.ue_contexts[target_c_rnti] = {
            "c_rnti": target_c_rnti,
            "ue_id": ue_id,
            "pci": self.pci,
            "cell_id": self.cell_id,
            "k_gnb": k_star,
            "k_rrc_enc": k_rrc_enc,
            "k_rrc_int": k_rrc_int,
            "k_up_enc": k_up_enc,
            "k_up_int": k_up_int,
            "srb1_pdcp": srb1_pdcp,
            "srb2_pdcp": srb2_pdcp,
            "amf_ue_ngap_id": req.get("amf_ue_ngap_id", 100),
            "ran_ue_ngap_id": target_c_rnti,
            "source_ue_id": source_ue_id,
            "source_controller": source_controller,
            "pdu_sessions": req.get("pdu_sessions", []),
            "forwarded_dl_packets": [],
            "delivered_dl_packets": [],
            "handover_state": "PREPARED",
            "as_security_active": True,
        }

        if getattr(self, "pdu_controller", None):
            pdu_id = 1
            dl_teid = self.pdu_controller.teid_allocator.allocate()
            pdcp_ent = PdcpEntity(rb_id=3, is_srb=False, entity_side="gnb")
            pdcp_ent.set_security(key_int=k_up_int, key_enc=k_up_enc)
            sdap_ent = SdapEntity(pdu_session_id=pdu_id, drb_id=1, has_ul_header=True, has_dl_header=False)
            ul_t = req.get("upf_teid", 0x1389)
            if isinstance(ul_t, (bytes, bytearray)):
                ul_t = int.from_bytes(ul_t, "big")
            self.pdu_controller.tunnels[target_c_rnti] = {
                pdu_id: {
                    "pdu_session_id": pdu_id,
                    "drb_id": 1,
                    "dl_teid": dl_teid,
                    "ul_teid": ul_t,
                    "upf_ip": req.get("upf_ip", "127.0.0.7"),
                    "qfi": 1,
                    "amf_ue_id": req.get("amf_ue_ngap_id", 1),
                    "ran_ue_id": target_c_rnti,
                    "pdcp_entity": pdcp_ent,
                    "sdap_entity": sdap_ent,
                }
            }

        # Build RRCReconfiguration with reconfigurationWithSync (TS 38.331 §5.3.5.3)
        rrc_reconf = encode_rrc_reconfiguration(
            tx_id=1,
            reconfiguration_with_sync={
                "target_pci": self.pci,
                "new_c_rnti": target_c_rnti,
                "t304": "ms1000",
                            },
            as_rrc_reconfiguration_only=False,
        )

        ack_bytes = xnap_encode_handover_request_ack(
            source_ue_id=source_ue_id,
            target_ue_id=target_c_rnti,
            pdu_session_id=1,
            qfi=1,
            rrc_container=rrc_reconf,
        )
        return ack_bytes

    def handle_xn_sn_status_transfer(self, sn_bytes: bytes) -> None:
        """Target gNB handles SNStatusTransfer."""
        dec = decode_sn_status_transfer(sn_bytes)
        target_c_rnti = dec.get("target_ue_id")
        ctx = self.ue_contexts.get(target_c_rnti)
        if ctx:
            ctx["sn_status"] = dec.get("drbs", [])

    def forward_user_plane_data(self, c_rnti: int, data: bytes) -> bool:
        """Source gNB forwards user plane packets to Target gNB during handover."""
        ctx = self.ue_contexts.get(c_rnti)
        if ctx and ctx.get("handover_in_progress"):
            tgt_ctrl = ctx.get("target_controller")
            tgt_c_rnti = ctx.get("target_c_rnti")
            if tgt_ctrl and tgt_c_rnti:
                tgt_ctrl.receive_forwarded_data(tgt_c_rnti, data)
                return True
        return False

    def receive_forwarded_data(self, target_c_rnti: int, data: bytes) -> None:
        """Target gNB receives forwarded DL data over Xn."""
        ctx = self.ue_contexts.get(target_c_rnti)
        if not ctx:
            return
        if ctx.get("handover_state") == "COMPLETED":
            self._send_dl_data_to_ue(target_c_rnti, data)
        else:
            ctx.setdefault("forwarded_dl_packets", []).append(data)

    def _send_dl_data_to_ue(self, c_rnti: int, data: bytes) -> None:
        """Deliver DL user plane packet to UE."""
        ctx = self.ue_contexts.get(c_rnti)
        if not ctx:
            return
        ctx.setdefault("delivered_dl_packets", []).append(data)
        if self.air_client:
            self.air_client.send({
                "msg_type": "DL_DATA",
                "c_rnti": c_rnti,
                "pci": self.pci,
                "data": data.hex(),
            })

    def initiate_path_switch(self, c_rnti: int) -> Optional[bytes]:
        """Target gNB sends PathSwitchRequest over N2 to AMF."""
        ctx = self.ue_contexts.get(c_rnti)
        if not ctx:
            return None

        amf_ue_id = ctx.get("amf_ue_ngap_id", 100)
        tun = self.pdu_controller.tunnels.get(c_rnti, {}).get(1, {}) if getattr(self, "pdu_controller", None) else {}
        target_dl_teid_int = tun.get("dl_teid", c_rnti)
        target_dl_teid_bytes = target_dl_teid_int.to_bytes(4, "big") if isinstance(target_dl_teid_int, int) else target_dl_teid_int
        target_dl_ip = (getattr(self, "pdu_controller", None) and getattr(self.pdu_controller, "gnb_ip", None)) or getattr(self, "gtpu_ip", None) or self.ip or "127.0.0.3"

        req_bytes = encode_path_switch_request(
            ran_ue_ngap_id=c_rnti,
            amf_ue_ngap_id=amf_ue_id,
            pdu_sessions=[{
                "pdu_session_id": 1,
                "target_dl_ip": target_dl_ip,
                "target_dl_teid": target_dl_teid_bytes,
                "qfi": 1,
            }],
            target_pci=self.pci,
        )

        now_ms = self.clock.now_ms() if self.clock else 0
        if getattr(self, 'trace_collector', None):
            self.trace_collector.write_event(
                make_trace_event(
                    run_id=self.run_id,
                    ts_sim_ms=now_ms,
                    src=format_node_name(self.cell_id) or "gNB#2",
                    dst="AMF",
                    kind="msg",
                    name="PathSwitchRequest",
                    proto="ngap",
                    iface="N2",
                    raw_hex=req_bytes.hex(),
                    plain_hex=req_bytes.hex(),
                    l4={"src": f"{self.ip}:38412", "dst": "127.0.0.1:38412", "ppid": 60},
                )
            )

        ctx["path_switch_sent"] = True

        if self.n2_client:
            loop = getattr(self.n2_client, "_loop", None)
            coro = self.n2_client.send_path_switch_request(
                c_rnti=c_rnti,
                pdu_session_id=1,
                target_dl_ip=target_dl_ip,
                target_dl_teid=target_dl_teid_bytes,
                target_pci=self.pci,
                amf_ue_id=amf_ue_id,
            )
            if loop and loop.is_running():
                asyncio.run_coroutine_threadsafe(coro, loop)
            else:
                try:
                    asyncio.get_running_loop().create_task(coro)
                except RuntimeError:
                    coro.close()

        # Call AMF handler if registered
        if self.amf_handler:
            try:
                ack_bytes = self.amf_handler(req_bytes)
                if ack_bytes:
                    self.handle_path_switch_ack(c_rnti, ack_bytes)
                    return ack_bytes
            except Exception as e:
                logger.warning(f"gNB {self.cell_id}: PathSwitch handler error: {e}")

        return req_bytes

    def handle_path_switch_ack(self, c_rnti: int, ack_bytes: bytes) -> None:
        """Target gNB receives PathSwitchRequestAcknowledge and sends UEContextRelease to Source."""
        ctx = self.ue_contexts.get(c_rnti)
        if not ctx:
            return

        now_ms = self.clock.now_ms() if self.clock else 0
        if getattr(self, 'trace_collector', None):
            self.trace_collector.write_event(
                make_trace_event(
                    run_id=self.run_id,
                    ts_sim_ms=now_ms,
                    src="AMF",
                    dst=format_node_name(self.cell_id) or "gNB#2",
                    kind="msg",
                    name="PathSwitchRequestAcknowledge",
                    proto="ngap",
                    iface="N2",
                    raw_hex=ack_bytes.hex(),
                    plain_hex=ack_bytes.hex(),
                    l4={"src": "127.0.0.1:38412", "dst": f"{self.ip}:38412", "ppid": 60},
                )
            )

        ctx["path_switch_ack_received"] = True

        source_ue_id = ctx.get("source_ue_id")
        source_ctrl = ctx.get("source_controller")
        source_pci = getattr(source_ctrl, "pci", None) if source_ctrl else (1 if self.pci == 2 else 2)
        if not source_ctrl and source_pci in self.xn_peers:
            source_ctrl = self.xn_peers[source_pci]
        if source_ue_id and getattr(self, "xn_server", None):
            rel_bytes = encode_ue_context_release(
                source_ue_id=source_ue_id,
                target_ue_id=c_rnti,
            )
            try:
                loop = asyncio.get_running_loop()
                loop.create_task(self.xn_server.send_ue_context_release(source_pci, rel_bytes))
            except RuntimeError:
                pass
        elif source_ue_id and source_ctrl:
            rel_bytes = encode_ue_context_release(
                source_ue_id=source_ue_id,
                target_ue_id=c_rnti,
            )
            if getattr(self, 'trace_collector', None):
                self.trace_collector.write_event(
                    make_trace_event(
                        run_id=self.run_id,
                        ts_sim_ms=now_ms,
                        src=format_node_name(self.cell_id) or "gNB#2",
                        dst=format_node_name(source_ctrl.cell_id) or "gNB#1",
                        kind="msg",
                        name="UEContextRelease",
                        proto="xnap",
                        iface="Xn",
                        raw_hex=rel_bytes.hex(),
                        plain_hex=rel_bytes.hex(),
                        ue=format_node_name(ctx.get("ue_id") or f"UE#{source_ue_id}"),
                        l4={"src": f"{self.ip}:38422", "dst": f"{source_ctrl.ip}:38422", "ppid": 61},
                    )
                )
            source_ctrl.handle_xn_ue_context_release(rel_bytes)

    def handle_xn_ue_context_release(self, rel_bytes: bytes) -> None:
        """Source gNB releases UE context following UEContextRelease."""
        dec = decode_ue_context_release(rel_bytes)
        source_ue_id = dec.get("source_ue_id")
        if getattr(self, 'trace_collector', None):
            self.trace_collector.write_event(
                make_trace_event(
                    run_id=self.run_id,
                    ts_sim_ms=self.clock.now_ms() if self.clock else 0,
                    src="gNB#2",
                    dst=format_node_name(self.cell_id) or "gNB#1",
                    kind="msg",
                    name="UEContextRelease",
                    proto="xnap",
                    iface="Xn",
                    raw_hex=rel_bytes.hex(),
                    plain_hex=rel_bytes.hex(),
                    l4={"src": "127.0.0.3:38422", "dst": f"{self.ip}:38422", "ppid": 61},
                )
            )
        if source_ue_id in self.ue_contexts:
            del self.ue_contexts[source_ue_id]
            logger.info(f"gNB {self.cell_id}: Released UE context 0x{source_ue_id:04x} following Xn handover")


    def initiate_n2_handover(
        self,
        source_c_rnti: int,
        target_pci: int,
        amf_handler: Optional[Callable[[bytes], Optional[bytes]]] = None,
    ) -> Dict[str, Any]:
        """Source gNB initiates N2 Handover to AMF (TS 38.413 §8.4.1)."""
        ctx = self.ue_contexts.get(source_c_rnti)
        if not ctx:
            raise ValueError(f"Unknown source C-RNTI 0x{source_c_rnti:04x}")

        amf_ue_id = ctx.get("amf_ue_ngap_id", 100)
        source_ue_id = source_c_rnti

        ho_reqd_bytes = encode_handover_required(
            amf_ue_ngap_id=amf_ue_id,
            ran_ue_ngap_id=source_ue_id,
            target_pci=target_pci,
        )

        now_ms = self.clock.now_ms() if self.clock else 0
        if getattr(self, "trace_collector", None):
            self.trace_collector.write_event(
                make_trace_event(
                    run_id=self.run_id,
                    ts_sim_ms=now_ms,
                    src=format_node_name(self.cell_id) or "gNB#1",
                    dst="AMF",
                    kind="msg",
                    name="HandoverRequired",
                    proto="ngap",
                    iface="N2",
                    raw_hex=ho_reqd_bytes.hex(),
                    plain_hex=ho_reqd_bytes.hex(),
                    l4={"src": f"{self.ip}:38412", "dst": "127.0.0.5:38412", "ppid": 60},
                )
            )

        ctx["handover_in_progress"] = True
        ctx["target_pci"] = target_pci

        handler = amf_handler or getattr(self, "amf_handler", None)
        if self.n2_client and not handler:
            loop = getattr(self.n2_client, "_loop", None)
            coro = self.n2_client.send_handover_required(
                c_rnti=source_c_rnti,
                target_pci=target_pci,
            )
            if loop and loop.is_running():
                asyncio.run_coroutine_threadsafe(coro, loop)
            else:
                try:
                    asyncio.get_running_loop().create_task(coro)
                except RuntimeError:
                    coro.close()
        cmd_bytes = None
        rrc_container = b""
        if handler:
            cmd_bytes = handler(ho_reqd_bytes)
            if cmd_bytes:
                rrc_container = self.handle_n2_handover_command(source_c_rnti, cmd_bytes)

        res = {
            "source_c_rnti": source_c_rnti,
            "target_pci": target_pci,
            "handover_required_bytes": ho_reqd_bytes,
            "handover_command_bytes": cmd_bytes,
            "rrc_container": rrc_container,
        }
        self.handover_history.append(res)
        return res

    def handle_n2_handover_request(self, msg: Any, pdu_bytes: Optional[bytes] = None) -> bytes:
        """Target gNB handles HandoverRequest from AMF (TS 38.413 8.4.2)."""
        from emu5g.ngap.codec import encode_handover_request_ack, build_target_to_source_container, decode_handover_request
        raw_pdu = pdu_bytes if pdu_bytes else (msg if isinstance(msg, (bytes, bytearray)) else None)
        if raw_pdu:
            req = decode_handover_request(raw_pdu)
            named_ies = req
        else:
            named_ies = msg.get("named_ies", {}) if isinstance(msg, dict) else {}
        amf_ue_id = named_ies.get("amf_ue_ngap_id", 1)
        target_c_rnti = self.id_allocator_c_rnti.allocate()
        nh = named_ies.get("nh") or named_ies.get("security_key")
        if not nh and "security_context" in named_ies:
            sec_ctx = named_ies["security_context"]
            nh_val = sec_ctx.get("nextHopNH", (0, 256))[0]
            nh = nh_val.to_bytes(32, "big") if isinstance(nh_val, int) else nh_val
        if not nh or len(nh) != 32:
            nh = (nh or b"").ljust(32, b"\x00")[:32]

        from emu5g.crypto.kdf import derive_k_gnb_star, derive_k_rrc_enc, derive_k_rrc_int, derive_k_up_enc, derive_k_up_int
        k_gnb_star = derive_k_gnb_star(nh, self.pci, getattr(self, "nr_arfcn", 600000))
        k_rrc_enc = derive_k_rrc_enc(k_gnb_star, 2)
        k_rrc_int = derive_k_rrc_int(k_gnb_star, 2)
        k_up_enc = derive_k_up_enc(k_gnb_star, 2)
        k_up_int = derive_k_up_int(k_gnb_star, 2)

        srb1_pdcp = PdcpEntity(rb_id=1, is_srb=True, entity_side="gnb")
        srb1_pdcp.set_security(
            key_int=k_rrc_int,
            key_enc=k_rrc_enc,
            enable_integrity=True,
            enable_ciphering=True,
            enable_tx_ciphering=True,
            enable_rx_ciphering=True,
        )
        srb2_pdcp = PdcpEntity(rb_id=2, is_srb=True, entity_side="gnb")
        srb2_pdcp.set_security(
            key_int=k_rrc_int,
            key_enc=k_rrc_enc,
            enable_integrity=True,
            enable_ciphering=True,
            enable_tx_ciphering=True,
            enable_rx_ciphering=True,
        )

        self.ue_contexts[target_c_rnti] = {
            "c_rnti": target_c_rnti,
            "ue_id": "ue1",
            "pci": self.pci,
            "cell_id": self.cell_id,
            "k_gnb": k_gnb_star,
            "k_rrc_enc": k_rrc_enc,
            "k_rrc_int": k_rrc_int,
            "k_up_enc": k_up_enc,
            "k_up_int": k_up_int,
            "srb1_pdcp": srb1_pdcp,
            "srb2_pdcp": srb2_pdcp,
            "amf_ue_ngap_id": amf_ue_id,
            "ran_ue_ngap_id": target_c_rnti,
            "forwarded_dl_packets": [],
            "delivered_dl_packets": [],
            "handover_state": "PREPARED",
            "handover_type": "N2",
            "as_security_active": True,
        }

        pdu_sess_list = named_ies.get("pdu_sessions", [])
        ul_teid_val = 1
        upf_ip_val = "127.0.0.7"
        if pdu_sess_list:
            ul_teid_val = pdu_sess_list[0].get("ul_teid", 1)
            upf_ip_val = pdu_sess_list[0].get("upf_ip", "127.0.0.7")

        if getattr(self, "pdu_controller", None):
            pdcp_ent = PdcpEntity(rb_id=3, is_srb=False, entity_side="gnb")
            pdcp_ent.set_security(key_int=k_up_int, key_enc=k_up_enc)
            sdap_ent = SdapEntity(pdu_session_id=1, drb_id=1, has_ul_header=True, has_dl_header=False)
            self.pdu_controller.tunnels[target_c_rnti] = {
                1: {
                    "pdu_session_id": 1,
                    "drb_id": 1,
                    "qfi": 1,
                    "dl_teid": target_c_rnti,
                    "ul_teid": ul_teid_val,
                    "upf_ip": upf_ip_val,
                    "upf_port": 2152,
                    "ue_ip": "10.45.0.2",
                    "k_up_enc": k_up_enc,
                    "pdcp_entity": pdcp_ent,
                    "sdap_entity": sdap_ent,
                }
            }

        rrc_reconf = encode_rrc_reconfiguration(
            tx_id=1,
            reconfiguration_with_sync={
                "target_pci": self.pci,
                "new_c_rnti": target_c_rnti,
                "t304": "ms1000",
                "ncc": named_ies.get("ncc", 1),
            },
            as_rrc_reconfiguration_only=True,
        )
        t_to_s = build_target_to_source_container(rrc_reconf)
        ack_bytes = encode_handover_request_ack(
            amf_ue_ngap_id=amf_ue_id,
            ran_ue_ngap_id=target_c_rnti,
            target_to_source_container=t_to_s,
            pdu_session_id=1,
            target_dl_ip=getattr(self, "gtpu_ip", self.ip or "127.0.0.3"),
            target_dl_teid=target_c_rnti.to_bytes(4, "big"),
        )
        now_ms = self.clock.now_ms() if self.clock else 0
        if getattr(self, "trace_collector", None):
            if raw_pdu:
                self.trace_collector.write_event(
                    make_trace_event(
                        run_id=self.run_id,
                        ts_sim_ms=now_ms,
                        src="AMF",
                        dst=format_node_name(self.cell_id) or "gNB#2",
                        kind="msg",
                        name="HandoverRequest",
                        proto="ngap",
                        iface="N2",
                        raw_hex=raw_pdu.hex(),
                        plain_hex=raw_pdu.hex(),
                        l4={"src": "127.0.0.5:38412", "dst": f"{self.ip}:38412", "ppid": 60},
                    )
                )
            self.trace_collector.write_event(
                make_trace_event(
                    run_id=self.run_id,
                    ts_sim_ms=now_ms,
                    src=format_node_name(self.cell_id) or "gNB#2",
                    dst="AMF",
                    kind="msg",
                    name="HandoverRequestAcknowledge",
                    proto="ngap",
                    iface="N2",
                    raw_hex=ack_bytes.hex(),
                    plain_hex=ack_bytes.hex(),
                    l4={"src": f"{self.ip}:38412", "dst": "127.0.0.5:38412", "ppid": 60},
                )
            )
        return ack_bytes

    def handle_n2_handover_command(self, source_c_rnti: int, cmd_bytes: bytes) -> bytes:
        """Source gNB handles HandoverCommand from AMF, delivers RRCReconfiguration down to UE."""
        ctx = self.ue_contexts.get(source_c_rnti)
        if not ctx:
            raise ValueError(f"Unknown source C-RNTI 0x{source_c_rnti:04x}")

        now_ms = self.clock.now_ms() if self.clock else 0
        if getattr(self, "trace_collector", None):
            self.trace_collector.write_event(
                make_trace_event(
                    run_id=self.run_id,
                    ts_sim_ms=now_ms,
                    src="AMF",
                    dst=format_node_name(self.cell_id) or "gNB#1",
                    kind="msg",
                    name="HandoverCommand",
                    proto="ngap",
                    iface="N2",
                    raw_hex=cmd_bytes.hex(),
                    plain_hex=cmd_bytes.hex(),
                    l4={"src": "127.0.0.5:38412", "dst": f"{self.ip}:38412", "ppid": 60},
                )
            )

        cmd_dec = decode_handover_command(cmd_bytes)
        t_to_s_raw = cmd_dec.get("target_to_source_container", b"")
        if cmd_dec.get("handover_type") == "fivegs-to-eps" or ctx.get("eps_fallback_ho"):
            nas_sec = cmd_dec.get("nas_security_parameters") or b"\x00\x00\x00\x01"
            mob_bytes = encode_mobility_from_nr_command(
                tx_id=1,
                target_rat="eutra",
                target_container=t_to_s_raw,
                nas_security_param=nas_sec,
            )
            srb1_pdcp = ctx.get("srb1_pdcp")
            enc_pdu = srb1_pdcp.send(mob_bytes) if srb1_pdcp else mob_bytes
            ue_id_str = ctx.get("ue_id", "ue1")
            if self.trace_callback:
                self.trace_callback(make_trace_event(
                    run_id=self.run_id,
                    ts_sim_ms=now_ms,
                    src=f"gNB#{self.pci}",
                    dst=f"UE#{ue_id_str}",
                    iface="Uu",
                    proto="nr-rrc",
                    channel="nr-rrc.dl.dcch",
                    name="MobilityFromNRCommand",
                    kind="msg",
                    raw_hex=mob_bytes.hex(),
                    plain_hex=mob_bytes.hex(),
                ))
            if self.air_client:
                self.air_client.send({
                    "msg_type": "DL_DCCH_MESSAGE",
                    "ue_id": ue_id_str,
                    "pci": self.pci,
                    "c_rnti": source_c_rnti,
                    "channel": "nr-rrc.dl.dcch",
                    "pdcp_pdu": enc_pdu.hex(),
                })
            return mob_bytes

        rrc_container = b""
        if t_to_s_raw:
            try:
                from pycrate_asn1dir import NGAP, RRCNR
                container = NGAP.NGAP_IEs.TargetNGRANNode_ToSourceNGRANNode_TransparentContainer
                container.from_aper(t_to_s_raw)
                inner_rrc = container.get_val().get("rRCContainer", b"")
                try:
                    if inner_rrc.startswith(b"\x00") and len(inner_rrc) > 2:
                        length = inner_rrc[1]
                        rrc_val_bytes = inner_rrc[2:2+length] if len(inner_rrc) >= 2 + length else inner_rrc[2:]
                    else:
                        rrc_val_bytes = inner_rrc
                    NR = RRCNR.NR_RRC_Definitions
                    NR.RRCReconfiguration.from_uper(rrc_val_bytes)
                    rrc_val = NR.RRCReconfiguration.get_val()
                    crit = rrc_val.get("criticalExtensions", ())
                    if crit and crit[0] == "rrcReconfiguration":
                        ies = crit[1]
                        tx_id = rrc_val.get("rrc-TransactionIdentifier", 1)
                        dl_dcch = NR.DL_DCCH_Message
                        dl_dcch.set_val({"message": ("c1", ("rrcReconfiguration", {"rrc-TransactionIdentifier": tx_id, "criticalExtensions": ("rrcReconfiguration", ies)}))})
                        rrc_container = dl_dcch.to_uper()
                    else:
                        rrc_container = rrc_val_bytes
                except Exception:
                    rrc_container = inner_rrc
            except Exception:
                rrc_container = t_to_s_raw

        srb1_pdcp = ctx.get("srb1_pdcp")
        enc_pdu = srb1_pdcp.send(rrc_container) if srb1_pdcp else rrc_container
        if self.air_client:
            self.air_client.send({
                "msg_type": "DL_DCCH_MESSAGE",
                "ue_id": ctx.get("ue_id", "ue1"),
                "pci": self.pci,
                "c_rnti": source_c_rnti,
                "channel": "nr-rrc.dl.dcch",
                "pdcp_pdu": enc_pdu.hex(),
                "target_pci": getattr(self, "target_enb_pci", 2),
            })

        return rrc_container

    def initiate_n2_handover_notify(self, c_rnti: int) -> Optional[bytes]:
        """Target gNB transmits HandoverNotify to AMF (TS 38.413 §8.4.3)."""
        ctx = self.ue_contexts.get(c_rnti)
        if not ctx:
            return None

        amf_ue_id = ctx.get("amf_ue_ngap_id", 100)
        notify_bytes = encode_handover_notify(
            amf_ue_ngap_id=amf_ue_id,
            ran_ue_ngap_id=c_rnti,
            target_pci=self.pci,
        )

        now_ms = self.clock.now_ms() if self.clock else 0
        if getattr(self, "trace_collector", None):
            self.trace_collector.write_event(
                make_trace_event(
                    run_id=self.run_id,
                    ts_sim_ms=now_ms,
                    src=format_node_name(self.cell_id) or "gNB#2",
                    dst="AMF",
                    kind="msg",
                    name="HandoverNotify",
                    proto="ngap",
                    iface="N2",
                    raw_hex=notify_bytes.hex(),
                    plain_hex=notify_bytes.hex(),
                    l4={"src": f"{self.ip}:38412", "dst": "127.0.0.5:38412", "ppid": 60},
                )
            )

        ctx["handover_notify_sent"] = True

        if self.n2_client:
            loop = getattr(self.n2_client, "_loop", None)
            coro = self.n2_client.send_handover_notify(c_rnti=c_rnti, target_pci=self.pci)
            if loop and loop.is_running():
                asyncio.run_coroutine_threadsafe(coro, loop)
            else:
                try:
                    asyncio.get_running_loop().create_task(coro)
                except RuntimeError:
                    coro.close()

        if self.amf_handler:
            try:
                rel_cmd = self.amf_handler(notify_bytes)
                return rel_cmd
            except Exception as e:
                logger.warning(f"gNB {self.cell_id}: AMF HandoverNotify handler error: {e}")

        return notify_bytes
