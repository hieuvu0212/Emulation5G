from emu5g.crypto.kdf import (
    derive_k_gnb_star,
    derive_k_rrc_enc,
    derive_k_rrc_int,
    derive_k_up_enc,
    derive_k_up_int,
)
from emu5g.rrc.nr_rrc_dcch import (
    decode_rrc_release,
    decode_rrc_resume,
    encode_rrc_resume_request,
    encode_rrc_resume_complete,
    compute_resume_mac_i,
    decode_rrc_reestablishment,
    encode_rrc_reestablishment_complete,
    compute_short_mac_i,
)
"""UE RRC Connection Controller (Task T1.1 per 3GPP TS 38.331 and TS 38.321).

Implements:
- 4-step RACH initiation following successful cell camping.
- Msg3 RRCSetupRequest transmission (UL-CCCH-Message, 39-bit randomValue, mo-Signalling).
- Starting T300 timer in virtual time via LocalClock.call_at.
- Reception of Msg4 (RRCSetup or RRCReject) with MAC CE UE Contention Resolution Identity.
- Contention resolution matching against Msg3 SDU.
- Stop T300, transition to RRC_CONNECTED, and initialization of PDCP SRB1 entity.
- Handling RRCReject waitTime and T300 expiry back to RRC_IDLE.
- Resilient untrusted message handling (corrupt packets logged with WARNING, thread preserved).
- TraceEvent emission with make_trace_event.
"""

from binascii import unhexlify
import logging
import random
from typing import Any, Callable, Dict, List, Optional, Tuple
import uuid

from emu5g.common.simclock import LocalClock
from emu5g.common.trace import make_trace_event
from emu5g.nas.fgmm import build_registration_request
from emu5g.protocols.pdcp import PdcpEntity
from emu5g.radio.air import AirClient, BI_TABLE_MS, UeRachController
from emu5g.rrc.nr_rrc_ccch import (
    decode_rrc_reject,
    decode_rrc_setup,
    encode_rrc_reestablishment_request,
    decode_rrc_reestablishment_request,
    encode_rrc_setup_request,
    generate_random_value_39,
    parse_mac_dl_sch_pdu,
    parse_t300_ms,
    verify_contention_resolution_ce,
)
import hmac
from emu5g.crypto.nia2 import compute_nia2
from emu5g.crypto.kdf import derive_k_asme_prime, derive_k_gnb, derive_k_rrc_enc, derive_k_rrc_int
from emu5g.protocols.pdcp import PdcpIntegrityError
from emu5g.rrc.nr_rrc_dcch import (
    decode_dl_information_transfer,
    decode_mobility_from_nr_command,
    decode_rrc_reconfiguration,
    encode_measurement_report,
    decode_rrc_security_mode_command,
    decode_rrc_ue_capability_enquiry,
    encode_rrc_reconfiguration_complete,
    encode_rrc_security_mode_complete,
    encode_rrc_security_mode_failure,
    encode_rrc_setup_complete,
    encode_rrc_ue_capability_information,
    encode_ul_information_transfer,
    decode_logged_measurement_configuration,
    decode_ue_information_request,
    encode_ue_information_response,
)
from emu5g.ue.capability import build_ue_capability_containers

logger = logging.getLogger(__name__)

STATE_RRC_IDLE = "RRC_IDLE"
STATE_RRC_INACTIVE = "RRC_INACTIVE"
STATE_WAIT_RAR = "WAIT_RAR"
STATE_WAIT_MSG4 = "WAIT_MSG4"
STATE_RRC_CONNECTED = "RRC_CONNECTED"
STATE_BACKOFF = "BACKOFF"


class UeRrcConnController:
    """Manages UE RRC Connection establishment and state transitions."""

    def __init__(
        self,
        ue_id: str,
        clock: LocalClock,
        pci: int = 1,
        t300_ms: int = 1000,
        seed: Optional[int] = None,
        trace_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
        run_id: Optional[str] = None,
        mcc: str = "001",
        mnc: str = "01",
        msin: str = "0000000001",
        suci_protection: str = "null",
        hnpk_id: int = 1,
        hn_pub_bytes: Optional[bytes] = None,
        usim: Optional[Any] = None,
        nas: Optional[Any] = None,
        air_client: Optional[AirClient] = None,
        require_ciphering: bool = False,
        capability_config_path: str = "data/ue_capability.yaml",
        n310_max: int = 20,
        t310_ms: int = 2000,
        position: Optional[Tuple[float, float]] = None,
        **kwargs: Any,
    ):
        if "send_callback" in kwargs:
            raise TypeError("send_callback is no longer a parameter")
        self.ue_id = ue_id
        self.capability_config_path = capability_config_path
        self.require_ciphering = require_ciphering
        self.clock = clock
        self.pci = pci
        self.t300_ms = parse_t300_ms(t300_ms)
        self.seed = seed
        self.trace_callback = trace_callback
        self.run_id = run_id or str(uuid.uuid4())

        self.state: str = STATE_RRC_IDLE
        self.inactive_as_context: Optional[Dict[str, Any]] = None
        self.establishment_cause: str = "mo-Signalling"

        self.random_value: Optional[int] = None
        self.msg3_bytes: Optional[bytes] = None
        self.tc_rnti: Optional[int] = None
        self.c_rnti: Optional[int] = None
        self.srb1_pdcp: Optional[PdcpEntity] = None
        self.srb2_pdcp: Optional[PdcpEntity] = None
        self.meas_config: Optional[Dict[str, Any]] = None
        self.filtered_rsrp: Dict[int, float] = {}
        self.l3_filter_k: int = 4
        self.a3_entering_timestamp: Optional[int] = None
        self.measurement_reports_sent: List[Dict[str, Any]] = []
        self.pdu_manager: Optional[Any] = None
        self.redirected_carrier_info: Optional[Dict[str, Any]] = None
        self.on_eps_fallback_callback: Optional[Any] = None

        self._t300_timer_handle: Optional[Any] = None
        self._wait_timer_handle: Optional[Any] = None
        self.can_reconnect: bool = True
        self.last_wait_time_s: Optional[int] = None

        self.contention_failed: bool = False
        self.had_contention_failure: bool = False
        self.retransmissions: int = 0

        # Air Client and RACH Controller (Task T1.1 via Air)
        if air_client is None or getattr(air_client, "sock", None) is None:
            raise ValueError("air_client is required and must be connected")
        self.air_client = air_client
        if hasattr(self.air_client, "on_close_callbacks"):
            self.air_client.on_close_callbacks.append(self.cancel_all_timers)
        self.rach_controller = UeRachController(
            ue_id=self.ue_id,
            air_client=self.air_client,
            local_clock=self.clock,
            pci=self.pci,
            seed=self.seed,
        )
        self.rach_controller.verify_ce_callback = self.verify_msg4_ce
        self.rach_controller.on_rach_success = self._on_rach_success
        self.rach_controller.on_rach_failure = self._on_rach_failure
        self.rach_controller.on_msg3_sent = self._on_msg3_sent
        self.rach_controller.on_state_change = self._on_rach_state_change
        rach_timer = getattr(self.rach_controller, "ra_contention_resolution_timer_ms", 64)
        if rach_timer not in (8, 16, 24, 32, 40, 48, 56, 64):
            rach_timer = 64
        self.rach_controller.ra_contention_resolution_timer_ms = rach_timer
        self.rach_controller.on_other_message = self.handle_incoming_message

        # 5GMM Registration State (Task T1.2)
        self._fgmm_state: str = "5GMM-DEREGISTERED"
        self._t3510_timer_handle: Optional[Any] = None
        self.t3510_ms: int = 15000
        self.registration_attempt_counter: int = 0
        self.t3517_ms: int = 15000
        self._t3517_timer_handle: Optional[Any] = None
        self.service_request_aborted: bool = False  # 15 s per TS 24.501 §10.2
        self.fiveg_guti: Optional[Dict[str, Any]] = None

        # AS Security State (Task T2.4 per TS 38.331 §5.3.4)
        self.as_security_active: bool = False
        self.k_gnb: Optional[bytes] = None
        self.k_rrc_int: Optional[bytes] = None
        self.k_rrc_enc: Optional[bytes] = None
        self.as_ciph_algo: Optional[str] = None
        self.as_integ_algo: Optional[str] = None
        self.as_security_failed: bool = False
        self.mcc = mcc
        self.mnc = mnc
        self.msin = msin
        self.suci_protection = suci_protection
        self.hnpk_id = hnpk_id
        self.hn_pub_bytes = hn_pub_bytes
        self.usim = usim

        # If USIM provided and has SUPI, parse MCC/MNC/MSIN from SUPI
        if self.usim is not None and getattr(self.usim, "supi", None):
            supi_str = self.usim.supi
            if supi_str.startswith("imsi-"):
                digits = supi_str[5:]
                if len(digits) >= 5:
                    self.mcc = digits[:3]
                    self.mnc = digits[3:5]
                    self.msin = digits[5:]

        # NAS layer (Task T2.2 / Review 20 §4.3)
        # RLF and RRC Re-establishment (TS 38.331 §5.3.7, §5.3.10)
        self.n310_counter: int = 0
        self.n310_max: int = n310_max
        self.n311_counter: int = 0
        self.n311_max: int = 1
        self.t310_ms: int = t310_ms
        self.t301_ms: int = 1000
        self._t310_timer_handle = None
        self._t301_timer_handle = None
        self.rlf_declared: bool = False
        self.rlf_count: int = 0
        self.reestablishment_context = None

        self.nas = nas
        if self.nas is None and self.usim is not None:
            from emu5g.ue.nas import UeNas
            ue_num = 1
            if isinstance(self.ue_id, str) and self.ue_id.isdigit():
                ue_num = int(self.ue_id)
            elif isinstance(self.ue_id, int):
                ue_num = self.ue_id
            self.nas = UeNas(
                usim=self.usim,
                clock=self.clock,
                ue_id=ue_num,
                pci=self.pci,
                mcc=self.mcc,
                mnc=self.mnc,
                run_id=self.run_id,
                send_ul_nas=self.send_ul_information_transfer,
                trace_callback=self.trace_callback,
            )
        if self.nas is not None:
            self.nas.send_ul_nas = self.send_ul_information_transfer
            self.nas.on_registered_callback = self._on_registered
            self.nas.on_deregistered_callback = self._on_deregistered
        self.logged_meas_config: Optional[Dict[str, Any]] = None
        self.logged_measurements: List[Dict[str, Any]] = []
        self._logged_mdt_timer_handle: Optional[Any] = None
        self._logged_mdt_start_ms: Optional[int] = None
        if position is not None:
            self.pos: Tuple[float, float] = (float(position[0]), float(position[1]))
        else:
            air_pos = getattr(air_client, "position", None)
            self.pos = (float(air_pos[0]), float(air_pos[1])) if air_pos else (0.0, 0.0)

    def _on_rach_state_change(self, new_state: str) -> None:
        if self.state == STATE_RRC_CONNECTED and new_state in ("WAIT_RAR", "WAIT_MSG4"):
            return
        if new_state == "BACKOFF":
            self.state = STATE_BACKOFF
            self.contention_failed = getattr(self.rach_controller, "contention_failed", False)
            self.had_contention_failure = getattr(self.rach_controller, "had_contention_failure", False)
        elif new_state == "WAIT_RAR":
            self.state = STATE_WAIT_RAR
        elif new_state == "WAIT_MSG4":
            self.state = STATE_WAIT_MSG4
            self.tc_rnti = self.rach_controller.tc_rnti
        elif new_state == "RA_PROBLEM":
            self.state = "RA_PROBLEM"
        elif new_state == "CONNECTED":
            self.state = STATE_RRC_CONNECTED

    def _on_msg3_sent(self, msg3: dict) -> None:
        if self.state == STATE_RRC_CONNECTED:
            return
        now_ms = self.clock.now_ms() if self.clock else 0
        self.state = STATE_WAIT_MSG4
        self.tc_rnti = self.rach_controller.tc_rnti
        self._cancel_t300()
        if self.clock:
            self._t300_timer_handle = self.clock.call_at(
                now_ms + self.t300_ms,
                self._on_t300_expired,
            )
        if self.trace_callback and self.msg3_bytes:
            src_name = self.ue_id if str(self.ue_id).startswith("UE#") else f"UE#{self.ue_id}"
            ev_req = make_trace_event(
                run_id=self.run_id,
                ts_sim_ms=now_ms,
                src=src_name,
                dst=f"gNB#{self.pci}",
                iface="Uu",
                proto="nr-rrc",
                channel="nr-rrc.ul.ccch",
                name="RRCSetupRequest",
                kind="msg",
                raw_hex=self.msg3_bytes.hex(),
            )
            self.trace_callback(ev_req)

    @property
    def fgmm_state(self) -> str:
        if self.nas is not None:
            return self.nas.state
        return getattr(self, "_fgmm_state", "5GMM-DEREGISTERED")

    @fgmm_state.setter
    def fgmm_state(self, val: str) -> None:
        self._fgmm_state = val
        if self.nas is not None:
            self.nas.state = val

    @property
    def last_registration_reject_cause(self) -> Optional[int]:
        return self.nas.last_registration_reject_cause if self.nas else None

    def _cancel_t300(self) -> None:
        if self._t300_timer_handle is not None:
            try:
                self.clock.cancel(self._t300_timer_handle)
            except Exception:
                pass
            self._t300_timer_handle = None

    def cancel_all_timers(self) -> None:
        """Cancel all pending RRC and NAS timers (TS 38.331, TS 24.501)."""
        handles = [
            "_t300_timer_handle",
            "_wait_timer_handle",
            "_t3510_timer_handle",
            "_t3517_timer_handle",
            "_t310_timer_handle",
            "_t301_timer_handle",
            "_logged_mdt_timer_handle",
        ]
        for h_attr in handles:
            h = getattr(self, h_attr, None)
            if h is not None and self.clock is not None:
                try:
                    self.clock.cancel(h)
                except Exception:
                    pass
                setattr(self, h_attr, None)
        if hasattr(self, "nas") and self.nas is not None and hasattr(self.nas, "cancel_all_timers"):
            try:
                self.nas.cancel_all_timers()
            except Exception:
                pass

    def update_position(self, x: float, y: float) -> None:
        """Update UE position locally and synchronize over AirProcess."""
        self.pos = (float(x), float(y))
        if self.air_client and hasattr(self.air_client, "update_position"):
            self.air_client.update_position(float(x), float(y))

    def stop(self) -> None:
        """Stop UE controller and cancel all active timers."""
        self.cancel_all_timers()

    def start_connection(
        self,
        establishment_cause: str = "mo-Signalling",
        preamble_index: int = 23,
        slot: int = 0,
    ) -> None:
        """Trigger RACH procedure to establish RRC connection."""
        if not self.can_reconnect:
            logger.info(f"UE {self.ue_id}: RRCReject waitTime active; cannot initiate connection yet")
            return

        self.establishment_cause = establishment_cause
        self.state = STATE_WAIT_RAR
        self.contention_failed = False
        self.as_security_active = False
        self._cancel_t300()
        self._cancel_logged_mdt_timer()

        # Generate Msg3 bytes
        s_tmsi = self.fiveg_guti.get("5g_s_tmsi") if self.fiveg_guti is not None else None
        self.random_value = generate_random_value_39(self.seed)
        self.msg3_bytes, _ = encode_rrc_setup_request(
            rand_val=self.random_value,
            establishment_cause=self.establishment_cause,
            seed=self.seed,
            s_tmsi=s_tmsi,
        )

        # Trigger RACH procedure via UeRachController (T0.2b)
        self.rach_controller.start_rach(
            preamble_index=preamble_index,
            slot=slot,
            msg3_sdu=self.msg3_bytes,
        )

    def verify_msg4_ce(self, ce_bytes: Optional[bytes]) -> bool:
        """Verify Msg4 MAC Contention Resolution Identity against Msg3."""
        if not ce_bytes or not verify_contention_resolution_ce(ce_bytes, self.msg3_bytes or b""):
            return False
        return True

    def handle_incoming_message(self, msg: Dict[str, Any]) -> None:
        """Defensively process incoming message from gNB / Air."""
        if not isinstance(msg, dict):
            logger.warning(f"UE {self.ue_id}: Received non-dict message; discarding")
            return

        msg_type = msg.get("msg_type")

        # PCCH Paging (Task T4.2 / TS 38.331 §5.3.2, TS 38.304 §7.1)
        if msg_type in ("BROADCAST", "PCCH_PAGING") or msg.get("channel") == "nr-rrc.pcch":
            ue_pos = msg.get("ue_position")
            if isinstance(ue_pos, (list, tuple)) and len(ue_pos) >= 2:
                self.pos = (float(ue_pos[0]), float(ue_pos[1]))
            msg_pci = msg.get("pci")
            rsrp_val = msg.get("rsrp_dbm")
            if msg_pci is not None and rsrp_val is not None:
                if not hasattr(self, "latest_cell_rsrp"):
                    self.latest_cell_rsrp = {}
                self.latest_cell_rsrp[int(msg_pci)] = float(rsrp_val)
                if (
                    float(rsrp_val) >= -120.0
                    and self.rlf_declared
                    and self.state != STATE_WAIT_MSG4
                ):
                    logger.info(
                        f"UE {self.ue_id}: Cell selection found suitable cell (PCI={msg_pci}, RSRP={float(rsrp_val):.1f} dBm); "
                        f"autonomously initiating RRC re-establishment"
                    )
                    self.initiate_rrc_reestablishment(target_pci=int(msg_pci))
                elif self.state == STATE_RRC_CONNECTED and self.pci in self.latest_cell_rsrp:
                    serv_rsrp = self.latest_cell_rsrp[self.pci]
                    neigh_list = [
                        {"pci": p, "rsrp_dbm": r}
                        for p, r in self.latest_cell_rsrp.items()
                        if p != self.pci
                    ]
                    self.update_radio_measurements(
                        serving_pci=self.pci,
                        serving_rsrp_dbm=serv_rsrp,
                        neighbor_measurements=neigh_list,
                    )
            if msg.get("channel") == "nr-rrc.bcch.dl.sch" or msg.get("name") == "NR SIB1":
                msg_pci = msg.get("pci")
                if self.state == STATE_RRC_CONNECTED and msg_pci == self.pci:
                    raw_hex = msg.get("raw_hex")
                    if raw_hex:
                        try:
                            from emu5g.rrc.nr_broadcast import decode_sib1
                            raw_bytes = unhexlify(raw_hex)
                            val = decode_sib1(raw_bytes)
                            choice_type = val.get("message", [None])[1][0]
                            if choice_type == "systemInformationBlockType1":
                                sib1_inner = val["message"][1][1]
                                plmn_list = sib1_inner.get("cellAccessRelatedInfo", {}).get("plmn-IdentityInfoList", [])
                                if plmn_list:
                                    tac_tuple = plmn_list[0].get("trackingAreaCode")
                                    if tac_tuple:
                                        tac_val = tac_tuple[0] if isinstance(tac_tuple, tuple) else tac_tuple
                                        tac_bytes = tac_val.to_bytes(3, "big") if isinstance(tac_val, int) else tac_val
                                        self.check_and_update_tracking_area(tac_bytes)
                        except Exception as e:
                            logger.warning(f"UE {self.ue_id}: Error parsing SIB1 for TAC: {e}")

            payload = msg.get("payload")
            paged_tmsis = []
            if payload:
                if isinstance(payload, str):
                    payload = unhexlify(payload)
                try:
                    from emu5g.rrc.nr_rrc_pcch import decode_rrc_paging
                    decoded_paging = decode_rrc_paging(payload)
                    paged_tmsis = decoded_paging.get("paging_records", [])
                except Exception as e:
                    logger.warning(f"UE {self.ue_id}: Failed to decode PCCH Paging: {e}")
            if not paged_tmsis and msg.get("s_tmsi") is not None:
                paged_tmsis = [msg.get("s_tmsi")]

            ue_s_tmsi = None
            if self.fiveg_guti is not None:
                ue_s_tmsi = self.fiveg_guti.get("5g_s_tmsi")
            if ue_s_tmsi is None and self.nas:
                ue_s_tmsi = getattr(self.nas, "fiveg_s_tmsi", None)

            if ue_s_tmsi is not None and ue_s_tmsi in paged_tmsis:
                logger.info(f"UE {self.ue_id}: Paged on PCCH for 5G-S-TMSI 0x{ue_s_tmsi:012x}; initiating mt-Access")
                if self.state in (STATE_RRC_IDLE, "RRC_IDLE", STATE_RRC_INACTIVE, "RRC_INACTIVE"):
                    self.start_connection(establishment_cause="mt-Access")
            return

        # DL-DRB User Plane Data
        if msg_type in ("DL_DRB_MESSAGE", "DL_DATA"):
            c_rnti = msg.get("c_rnti")
            if self.c_rnti is not None and c_rnti is not None and c_rnti != self.c_rnti:
                return  # not for this UE
            if getattr(self, "pdu_manager", None):
                self.pdu_manager.handle_dl_drb_air_message(msg)
            return

        # DL-DCCH (Task T2.2, T2.4 / TS 38.331 §5.3.4, §5.3.7)
        if msg_type in ("DL_DCCH", "DL_DCCH_MESSAGE"):
            c_rnti = msg.get("c_rnti")
            if self.c_rnti is None or c_rnti is None or c_rnti != self.c_rnti:
                return  # not for this UE

            pdcp_hex = msg.get("pdcp_pdu")
            if not pdcp_hex:
                logger.warning(f"UE {self.ue_id}: DL-DCCH missing pdcp_pdu; discarding")
                return
            try:
                pdcp_bytes = unhexlify(pdcp_hex)
            except Exception as e:
                logger.warning(f"UE {self.ue_id}: Malformed DL-DCCH PDCP hex: {e}; discarding")
                return

            if self.as_security_active:
                srb_id = msg.get("srb_id", 1)
                if srb_id == 2:
                    target_pdcp = getattr(self, "srb2_pdcp", None)
                    if not target_pdcp:
                        logger.warning(f"UE {self.ue_id}: Received DL-DCCH on SRB2 but SRB2 not established; discarding")
                        return
                else:
                    target_pdcp = self.srb1_pdcp
                    if not target_pdcp:
                        logger.warning(f"UE {self.ue_id}: Received DL-DCCH on SRB1 but SRB1 not established; discarding")
                        return

                try:
                    rrc_bytes = target_pdcp.receive(pdcp_bytes)
                except PdcpIntegrityError as pie:
                    logger.warning(f"UE {self.ue_id}: PDCP integrity check failed outside SMC: {pie}; discarding")
                    self.integrity_failures = getattr(self, "integrity_failures", 0) + 1
                    return
                except Exception as e:
                    logger.warning(f"UE {self.ue_id}: Failed to receive PDCP PDU: {e}; discarding")
                    return

                if not rrc_bytes:
                    return

                try:
                    decoded_rel = decode_rrc_release(rrc_bytes)
                except Exception:
                    decoded_rel = None

                if decoded_rel is not None:
                    self._handle_rrc_release(decoded_rel)
                    return

                try:
                    decoded_enquiry = decode_rrc_ue_capability_enquiry(rrc_bytes)
                except Exception:
                    decoded_enquiry = None

                if decoded_enquiry is not None:
                    self._handle_ue_capability_enquiry(decoded_enquiry)
                    return

                try:
                    decoded_reconf = decode_rrc_reconfiguration(rrc_bytes)
                except Exception:
                    decoded_reconf = None

                if decoded_reconf is not None:
                    self._handle_rrc_reconfiguration(decoded_reconf)
                    return

                try:
                    decoded_log_cfg = decode_logged_measurement_configuration(rrc_bytes)
                except Exception:
                    decoded_log_cfg = None

                if decoded_log_cfg is not None:
                    self.logged_meas_config = decoded_log_cfg
                    logger.info(f"UE {self.ue_id}: Received LoggedMeasurementConfiguration: {decoded_log_cfg}")
                    return

                try:
                    decoded_info_req = decode_ue_information_request(rrc_bytes)
                except Exception:
                    decoded_info_req = None

                if decoded_info_req is not None:
                    logger.info(f"UE {self.ue_id}: Received UEInformationRequest: {decoded_info_req}")
                    if decoded_info_req.get("log_meas_report_req"):
                        self.send_ue_information_response(tx_id=decoded_info_req.get("tx_id", 1))
                    return

                try:
                    decoded_mob = decode_mobility_from_nr_command(rrc_bytes)
                except Exception:
                    decoded_mob = None

                if decoded_mob is not None:
                    nas_sec = decoded_mob.get("nas_security_param") or b"\x00\x00\x00\x00"
                    dl_nas_cnt = int.from_bytes(nas_sec[:4], "big") if len(nas_sec) >= 4 else 0
                    k_asme_p = (
                        derive_k_asme_prime(self.nas.k_amf, dl_nas_count=dl_nas_cnt)
                        if (self.nas and getattr(self.nas, "k_amf", None))
                        else None
                    )
                    if callable(self.on_eps_fallback_callback):
                        self.on_eps_fallback_callback(
                            "handover",
                            {
                                "lte_rrc_bytes": decoded_mob["target_container"],
                                "k_asme": k_asme_p,
                                "nas_security_param": nas_sec,
                            },
                        )
                    return

                try:
                    decoded = decode_dl_information_transfer(rrc_bytes)
                    nas_bytes = decoded.get("dedicated_nas_bytes", b"")
                    if self.nas and nas_bytes:
                        self.nas.handle_dl_nas(nas_bytes)
                    return
                except Exception as e:
                    logger.warning(f"UE {self.ue_id}: Failed to decode DL-DCCH PDU: {e}; discarding")
                    return
            else:
                try:
                    rrc_bytes = self.srb1_pdcp.receive(pdcp_bytes) if self.srb1_pdcp else pdcp_bytes
                except Exception as e:
                    logger.warning(f"UE {self.ue_id}: Failed to receive PDCP PDU: {e}; discarding")
                    return

                if not rrc_bytes:
                    return

                try:
                    decoded_rel = decode_rrc_release(rrc_bytes)
                except Exception:
                    decoded_rel = None

                if decoded_rel is not None:
                    self._handle_rrc_release(decoded_rel)
                    return

                try:
                    decoded_smc = decode_rrc_security_mode_command(rrc_bytes)
                except Exception:
                    decoded_smc = None

                if decoded_smc is not None:
                    self._handle_security_mode_command(decoded_smc, pdcp_bytes, rrc_bytes)
                    return

                try:
                    decoded_enquiry = decode_rrc_ue_capability_enquiry(rrc_bytes)
                except Exception:
                    decoded_enquiry = None

                if decoded_enquiry is not None:
                    logger.warning(
                        f"UE {self.ue_id}: Received UECapabilityEnquiry before AS security active; discarding"
                    )
                    return

                try:
                    decoded_info_req = decode_ue_information_request(rrc_bytes)
                except Exception:
                    decoded_info_req = None

                if decoded_info_req is not None:
                    logger.warning(
                        f"UE {self.ue_id}: Received UEInformationRequest before AS security active; discarding"
                    )
                    return

                try:
                    decoded = decode_dl_information_transfer(rrc_bytes)
                    nas_bytes = decoded.get("dedicated_nas_bytes", b"")
                    if self.nas and nas_bytes:
                        self.nas.handle_dl_nas(nas_bytes)
                    return
                except Exception as e:
                    logger.warning(f"UE {self.ue_id}: Failed to decode DL-DCCH PDU: {e}; discarding")
                    return

        # Forward RACH messages to rach_controller
        if msg_type in ("RAR_MSG2", "MSG4_RRC_SETUP", "MSG4_RRC_RESUME", "MSG4_RRC_REJECT", "MSG4_RRC_REESTABLISHMENT"):
            self.rach_controller.handle_incoming_message(msg)

    def _on_rach_success(self, c_rnti: int, ccch_sdu: bytes) -> None:
        """Callback invoked by UeRachController upon contention resolution match."""
        self._cancel_t300()
        self.c_rnti = c_rnti
        self.tc_rnti = c_rnti

        if not ccch_sdu:
            logger.warning(f"UE {self.ue_id}: Missing RRCSetup payload in Msg4")
            return

        res_decoded = None
        try:
            res_decoded = decode_rrc_resume(ccch_sdu)
        except Exception:
            pass

        if res_decoded and getattr(self, "inactive_as_context", None):
            self._cancel_t300()
            self.c_rnti = c_rnti
            self.tc_rnti = c_rnti

            old_k_gnb = self.inactive_as_context["k_gnb"]
            nr_arfcn = getattr(self, "nr_arfcn", 600000)
            k_gnb_star = derive_k_gnb_star(old_k_gnb, self.pci, nr_arfcn)
            self.k_gnb = k_gnb_star

            self.k_rrc_enc = derive_k_rrc_enc(k_gnb_star, 2)
            self.k_rrc_int = derive_k_rrc_int(k_gnb_star, 2)
            self.k_up_enc = derive_k_up_enc(k_gnb_star, 2)
            self.k_up_int = derive_k_up_int(k_gnb_star, 2)

            self.srb1_pdcp = PdcpEntity(rb_id=1, is_srb=True, entity_side="ue")
            self.srb1_pdcp.set_security(
                key_int=self.k_rrc_int,
                key_enc=self.k_rrc_enc,
                enable_integrity=True,
                enable_ciphering=True,
                enable_tx_ciphering=True,
                enable_rx_ciphering=True,
            )
            self.as_security_active = True
            self.state = STATE_RRC_CONNECTED
            logger.info(f"UE {self.ue_id}: RRC Connection resumed! C-RNTI=0x{self.c_rnti:04x}")

            now_ms = self.clock.now_ms() if self.clock else 0
            if self.trace_callback:
                self.trace_callback(make_trace_event(
                    run_id=self.run_id,
                    ts_sim_ms=now_ms,
                    src=f"UE#{self.ue_id}",
                    dst=f"gNB#{self.pci}",
                    iface="Uu",
                    name="RRC_CONNECTED",
                    kind="state",
                    state="RRC_CONNECTED",
                ))

            self.send_rrc_resume_complete(tx_id=res_decoded.get("tx_id", 1))
            return

        reestab_decoded = None
        try:
            reestab_decoded = decode_rrc_reestablishment(ccch_sdu)
        except Exception:
            pass

        if reestab_decoded:
            self._cancel_t300()
            if self.clock and self._t301_timer_handle:
                self.clock.cancel(self._t301_timer_handle)
                self._t301_timer_handle = None

            self.c_rnti = c_rnti
            self.tc_rnti = c_rnti

            # TS 38.331 §5.3.7.5: Derive new KgNB* and RRC/UP keys
            ncc = reestab_decoded.get("next_hop_chaining_count", 0)
            nr_arfcn = getattr(self, "nr_arfcn", 600000)
            k_gnb_star = derive_k_gnb_star(self.k_gnb or b"\x00" * 32, self.pci, nr_arfcn)
            self.k_gnb = k_gnb_star

            self.k_rrc_enc = derive_k_rrc_enc(k_gnb_star, 2)
            self.k_rrc_int = derive_k_rrc_int(k_gnb_star, 2)
            self.k_up_enc = derive_k_up_enc(k_gnb_star, 2)
            self.k_up_int = derive_k_up_int(k_gnb_star, 2)

            self.srb1_pdcp = PdcpEntity(rb_id=1, is_srb=True, entity_side="ue")
            self.srb1_pdcp.set_security(
                key_int=self.k_rrc_int,
                key_enc=self.k_rrc_enc,
                enable_integrity=True,
                enable_ciphering=True,
                enable_tx_ciphering=True,
                enable_rx_ciphering=True,
            )
            self.as_security_active = True
            self.state = STATE_RRC_CONNECTED
            self.rlf_declared = False
            self.n310_counter = 0
            self.reestablishment_context = None
            logger.info(f"UE {self.ue_id}: RRC Connection re-established! C-RNTI=0x{self.c_rnti:04x}")

            now_ms = self.clock.now_ms() if self.clock else 0
            if self.trace_callback:
                self.trace_callback(make_trace_event(
                    run_id=self.run_id,
                    ts_sim_ms=now_ms,
                    src=f"UE#{self.ue_id}",
                    dst=f"gNB#{self.pci}",
                    iface="Uu",
                    name="RRC_CONNECTED",
                    kind="state",
                    state="RRC_CONNECTED",
                ))

            self.send_rrc_reestablishment_complete(tx_id=reestab_decoded.get("tx_id", 0))
            return

        try:
            setup_decoded = decode_rrc_setup(ccch_sdu)
        except Exception as e:
            logger.warning(f"UE {self.ue_id}: Malformed RRCSetup PDU: {e}; discarding")
            return

        # Verify SRB1 configuration in radioBearerConfig
        srb_list = setup_decoded.get("srb_to_add_mod_list", [])
        has_srb1 = any(item.get("srb-Identity") == 1 for item in srb_list)
        if not has_srb1:
            logger.warning(f"UE {self.ue_id}: RRCSetup missing SRB1; rejecting setup")
            self.state = STATE_RRC_IDLE
            return

        # Setup SRB1 PDCP entity and transition to RRC_CONNECTED
        self.srb1_pdcp = PdcpEntity(rb_id=1, is_srb=True, entity_side="ue")
        self.state = STATE_RRC_CONNECTED
        logger.info(
            f"UE {self.ue_id}: RRC Connection established! C-RNTI=0x{self.c_rnti:04x}, SRB1 PDCP entity active."
        )

        now_ms = self.clock.now_ms() if self.clock else 0
        if self.trace_callback:
            ev_state = make_trace_event(
                run_id=self.run_id,
                ts_sim_ms=now_ms,
                src=f"UE#{self.ue_id}",
                dst=f"gNB#{self.pci}",
                iface="Uu",
                name="RRC_CONNECTED",
                kind="state",
                state="RRC_CONNECTED",
            )
            self.trace_callback(ev_state)

        # Initiate RRCSetupComplete with Registration Request (Task T1.2)
        self.send_rrc_setup_complete(tx_id=setup_decoded.get("tx_id", 1))

    def _on_rach_failure(self, reason: str, *args: Any) -> None:
        """Callback invoked by UeRachController upon contention failure or reject."""
        if reason == "RRCReject":
            self._cancel_t300()
            self.state = STATE_RRC_IDLE
            self.can_reconnect = False
            raw_sdu = args[0] if len(args) > 0 else b""
            wait_time_s = args[1] if len(args) > 1 else 2
            if raw_sdu:
                try:
                    rej_decoded = decode_rrc_reject(raw_sdu)
                    if rej_decoded.get("wait_time_s"):
                        wait_time_s = rej_decoded["wait_time_s"]
                except Exception as e:
                    logger.warning(f"UE {self.ue_id}: Failed to decode RRCReject: {e}")
            self.last_wait_time_s = wait_time_s
            now_ms = self.clock.now_ms() if self.clock else 0
            wait_ms = wait_time_s * 1000
            self._wait_timer_handle = self.clock.call_at(
                now_ms + wait_ms,
                self._on_reject_wait_expired,
            )
            if self.trace_callback:
                ev_rej = make_trace_event(
                    run_id=self.run_id,
                    ts_sim_ms=now_ms,
                    src=f"UE#{self.ue_id}",
                    dst=f"gNB#{self.pci}",
                    iface="Uu",
                    name="RRC_IDLE",
                    kind="state",
                    state="RRC_IDLE",
                )
                self.trace_callback(ev_rej)

        elif reason == "contention_mismatch":
            self.contention_failed = True
            self.had_contention_failure = True
            self.state = STATE_BACKOFF

        elif reason == "RA_PROBLEM":
            self.state = "RA_PROBLEM"

    def _on_t300_expired(self) -> None:
        """Callback when T300 timer expires without Msg4 (TS 38.331 §5.3.3.7)."""
        if self.state != STATE_RRC_CONNECTED:
            logger.warning(f"UE {self.ue_id}: T300 expired without receiving RRCSetup/RRCReject; returning to RRC_IDLE")
            self._t300_timer_handle = None
            self.state = STATE_RRC_IDLE
            self.rach_controller.reset()

            now_ms = self.clock.now_ms() if self.clock else 0
            if self.trace_callback:
                src_name = self.ue_id if str(self.ue_id).startswith("UE#") else f"UE#{self.ue_id}"
                ev_state = make_trace_event(
                    run_id=self.run_id,
                    ts_sim_ms=now_ms,
                    src=src_name,
                    dst=f"gNB#{self.pci}",
                    iface="Uu",
                    name="RRC_IDLE",
                    kind="state",
                    state="RRC_IDLE",
                )
                self.trace_callback(ev_state)

    def _on_reject_wait_expired(self) -> None:
        """Callback when RRCReject waitTime has elapsed."""
        logger.info(f"UE {self.ue_id}: RRCReject waitTime elapsed; ready to reconnect")
        self._wait_timer_handle = None
        self.can_reconnect = True

    def send_rrc_setup_complete(self, tx_id: int = 1) -> bytes:
        """Transmit RRCSetupComplete over SRB1 carrying NAS Registration Request (TS 38.331 §5.3.3.4)."""
        now_ms = self.clock.now_ms()

        # 1. Check whether UE is already 5GMM-REGISTERED with active NAS security (Service Request vs Initial Registration)
        is_registered_reconnect = bool(
            self.nas
            and getattr(self.nas, "state", None) == "5GMM-REGISTERED"
            and getattr(self.nas, "nas_security_active", False)
        )
        if not is_registered_reconnect and self.establishment_cause != "mt-Access":
            self.fgmm_state = "5GMM-REGISTERED-INITIATED"

        # 2. Start T3510 / T3517 timer (15 s virtual time, TS 24.501 §10.2)
        if self.establishment_cause == "mt-Access":
            self._start_t3517()
        else:
            self.registration_attempt_counter = 1
            if self._t3510_timer_handle is not None:
                try:
                    self.clock.cancel(self._t3510_timer_handle)
                except Exception:
                    pass
            self._t3510_timer_handle = self.clock.call_at(
                now_ms + self.t3510_ms,
                self._on_t3510_expired,
            )
            if self.trace_callback:
                ev_t3510 = make_trace_event(
                    run_id=self.run_id,
                    ts_sim_ms=now_ms,
                    src=f"UE#{self.ue_id}",
                    dst=f"gNB#{self.pci}",
                    iface="Uu",
                    name="T3510 started",
                    kind="timer",
                )
                self.trace_callback(ev_t3510)

        # 3. Build NAS PDU (Service Request when registered / mt-Access, else Registration Request)
        is_service_req = self.establishment_cause == "mt-Access" or is_registered_reconnect
        if is_service_req:
            from emu5g.nas.fgmm import encode_service_request
            ue_s_tmsi = self.fiveg_guti.get("5g_s_tmsi") if self.fiveg_guti is not None else 0x004112345678
            ng_ksi = getattr(self.nas, "ngksi", 1) if self.nas else 1
            service_type = 2 if self.establishment_cause == "mt-Access" else 0
            plain_sr = encode_service_request(ng_ksi=ng_ksi, service_type=service_type, s_tmsi=ue_s_tmsi)
            if self.nas and getattr(self.nas, "nas_sec_ctx", None) and self.nas.nas_security_active:
                nas_pdu = self.nas.nas_sec_ctx.protect_nas_pdu(
                    plain_pdu=plain_sr,
                    sec_hdr_type=1,  # SEC_HDR_INTEGRITY (TS 24.501 §4.4.4.2)
                    direction=0,     # NAS_DIR_UPLINK
                )
                self.nas.last_tx_ul_count = self.nas.nas_sec_ctx.ul_count - 1
            else:
                nas_pdu = plain_sr
        else:
            nas_pdu = build_registration_request(
                mcc=self.mcc,
                mnc=self.mnc,
                msin=self.msin,
                ngksi=7,
                follow_on_req=True,
                suci_protection=self.suci_protection,
                hnpk_id=self.hnpk_id,
                hn_pub_bytes=self.hn_pub_bytes,
            )
        self.nas_pdu_bytes = nas_pdu
        if not is_service_req and self.nas is not None and hasattr(self.nas, "record_registration_request"):
            self.nas.record_registration_request(nas_pdu)

        # 4. Build RRCSetupComplete
        registered_amf = None
        s_tmsi = None
        if self.fiveg_guti is not None:
            registered_amf = self.fiveg_guti.get("guami")
            s_tmsi = self.fiveg_guti.get("5g_s_tmsi")

        has_log_meas = bool(len(self.logged_measurements) > 0)
        rrc_pdu = encode_rrc_setup_complete(
            tx_id=tx_id,
            selected_plmn_id=1,
            dedicated_nas_bytes=nas_pdu,
            registered_amf=registered_amf,
            s_tmsi=s_tmsi,
            log_meas_available=has_log_meas,
        )

        # 5. Send via PDCP SRB1
        pdcp_pdu = self.srb1_pdcp.send(rrc_pdu) if self.srb1_pdcp else rrc_pdu

        if self.trace_callback:
            ev_rrc = make_trace_event(
                run_id=self.run_id,
                ts_sim_ms=now_ms,
                src=f"UE#{self.ue_id}",
                dst=f"gNB#{self.pci}",
                iface="Uu",
                proto="nr-rrc",
                channel="nr-rrc.ul.dcch",
                name="RRCSetupComplete",
                kind="msg",
                raw_hex=rrc_pdu.hex(),
                plain_hex=rrc_pdu.hex(),
            )
            self.trace_callback(ev_rrc)

        msg = {
            "msg_type": "UL_DCCH_MESSAGE",
            "ue_id": self.ue_id,
            "pci": self.pci,
            "c_rnti": self.c_rnti,
            "channel": "nr-rrc.ul.dcch",
            "pdcp_pdu": pdcp_pdu.hex(),
        }
        self.air_client.send(msg)

        return rrc_pdu

    def _on_t3510_expired(self) -> None:
        """Callback when T3510 expires (TS 24.501 §5.5.1.2.6, §10.2)."""
        logger.warning(f"UE {self.ue_id}: T3510 expired (attempt {self.registration_attempt_counter}/5)")
        self._t3510_timer_handle = None
        now_ms = self.clock.now_ms() if self.clock else 0
        if self.trace_callback:
            ev_exp = make_trace_event(
                run_id=self.run_id,
                ts_sim_ms=now_ms,
                src=f"UE#{self.ue_id}",
                dst=f"AMF",
                iface="N1",
                name="T3510 expired",
                kind="timer",
            )
            self.trace_callback(ev_exp)

        if self.registration_attempt_counter < 5:
            self.registration_attempt_counter += 1
            if self.clock:
                self._t3510_timer_handle = self.clock.call_at(
                    now_ms + self.t3510_ms,
                    self._on_t3510_expired,
                )
            nas_pdu = (
                getattr(self.nas, "last_reg_request_pdu", None)
                if self.nas
                else getattr(self, "nas_pdu_bytes", None)
            ) or getattr(self, "nas_pdu_bytes", None)
            if nas_pdu:
                self.send_ul_information_transfer(nas_pdu)
        else:
            logger.warning(
                f"UE {self.ue_id}: T3510 expired 5 times; aborting registration, transition to 5GMM-DEREGISTERED"
            )
            self.state = STATE_RRC_IDLE
            if self.nas:
                self.nas.state = "5GMM-DEREGISTERED"
                self.nas.substate = "ATTEMPTING-REGISTRATION"

    def send_ul_information_transfer(self, nas_pdu: bytes) -> Optional[bytes]:
        """Transmit ULInformationTransfer over SRB1 (UL-DCCH) carrying dedicated NAS (TS 38.331 §5.3.7.3)."""
        now_ms = self.clock.now_ms() if self.clock else 0
        rrc_pdu = encode_ul_information_transfer(dedicated_nas_bytes=nas_pdu)
        pdcp_pdu = self.srb1_pdcp.send(rrc_pdu) if self.srb1_pdcp else rrc_pdu

        if self.trace_callback:
            ev_rrc = make_trace_event(
                run_id=self.run_id,
                ts_sim_ms=now_ms,
                src=f"UE#{self.ue_id}",
                dst=f"gNB#{self.pci}",
                iface="Uu",
                proto="nr-rrc",
                channel="nr-rrc.ul.dcch",
                name="ULInformationTransfer",
                kind="msg",
                raw_hex=rrc_pdu.hex(),
                plain_hex=rrc_pdu.hex(),
            )
            self.trace_callback(ev_rrc)

        msg = {
            "msg_type": "UL_DCCH_MESSAGE",
            "ue_id": self.ue_id,
            "pci": self.pci,
            "c_rnti": self.c_rnti,
            "channel": "nr-rrc.ul.dcch",
            "pdcp_pdu": pdcp_pdu.hex(),
        }
        self.air_client.send(msg)

        return rrc_pdu

    def _handle_security_mode_command(
        self, decoded_smc: Dict[str, Any], pdcp_bytes: bytes, rrc_bytes: bytes
    ) -> None:
        """Handle incoming RRC SecurityModeCommand (TS 38.331 §5.3.4.3).

        1. Verifies indicated algorithms against UE security configuration.
        2. If invalid or ciphering is required but NEA0 is requested: sends SecurityModeFailure (unprotected).
        3. Derives candidate keys (K_gNB, K_RRCint, K_RRCenc).
        4. Verifies MAC-I of SecurityModeCommand PDU using candidate K_RRCint before enabling integrity on PDCP.
        5. If MAC-I fails: sends SecurityModeFailure (unprotected).
        6. Transmits SecurityModeComplete (integrity protected, NOT ciphered).
        7. Activates UL and DL ciphering on SRB1 PDCP after transmitting Complete.
        """
        tx_id = decoded_smc.get("tx_id", 1)
        ciph_algo = decoded_smc.get("ciphering_algorithm", "nea2")
        integ_algo = decoded_smc.get("integrity_algorithm", "nia2")

        # Validate integrity algorithm (UE only supports NIA2)
        if integ_algo != "nia2":
            logger.warning(f"UE {self.ue_id}: Unsupported integrity algorithm '{integ_algo}'; sending SecurityModeFailure")
            self._send_security_mode_failure(tx_id=tx_id)
            return

        # Validate ciphering algorithm (UE only supports EA0 and EA2 reported in capabilities)
        if ciph_algo not in ("nea0", "nea2"):
            logger.warning(f"UE {self.ue_id}: Unsupported ciphering algorithm '{ciph_algo}'; sending SecurityModeFailure")
            self._send_security_mode_failure(tx_id=tx_id)
            return

        # Validate ciphering algorithm (no NEA0 allowed when ciphering is required)
        if ciph_algo == "nea0" and self.require_ciphering:
            logger.warning(f"UE {self.ue_id}: NEA0 rejected because ciphering is required; sending SecurityModeFailure")
            self._send_security_mode_failure(tx_id=tx_id)
            return

        if not self.nas or not getattr(self.nas, "k_amf", None):
            logger.warning(f"UE {self.ue_id}: Missing K_AMF; cannot derive AS keys; sending SecurityModeFailure")
            self._send_security_mode_failure(tx_id=tx_id)
            return

        # Derive candidate keys
        ul_count = getattr(self.nas, "last_tx_ul_count", 0)
        k_gnb = derive_k_gnb(k_amf=self.nas.k_amf, count=ul_count, access_type=1)
        alg_id_enc = 2 if ciph_algo == "nea2" else (1 if ciph_algo == "nea1" else (3 if ciph_algo == "nea3" else 0))
        alg_id_int = 2 if integ_algo == "nia2" else (1 if integ_algo == "nia1" else (3 if integ_algo == "nia3" else 0))
        k_rrc_int = derive_k_rrc_int(k_gnb, algorithm_id=alg_id_int)
        k_rrc_enc = derive_k_rrc_enc(k_gnb, algorithm_id=alg_id_enc)

        # Verify MAC-I of SecurityModeCommand PDU before enabling integrity on PDCP entity
        rx_mac_i = pdcp_bytes[-4:]
        rx_count = self.srb1_pdcp.last_rx_count if self.srb1_pdcp else 0
        bearer = self.srb1_pdcp.bearer if self.srb1_pdcp else 0
        rx_dir = self.srb1_pdcp.rx_direction if self.srb1_pdcp else 1
        calc_mac_i = compute_nia2(
            k_rrc_int,
            count=rx_count,
            bearer=bearer,
            direction=rx_dir,
            message=pdcp_bytes[:2] + rrc_bytes,
        )
        if not hmac.compare_digest(calc_mac_i, rx_mac_i):
            logger.warning(f"UE {self.ue_id}: SecurityModeCommand MAC-I mismatch; sending SecurityModeFailure")
            self._send_security_mode_failure(tx_id=tx_id)
            return

        self.k_gnb = k_gnb
        self.k_rrc_int = k_rrc_int
        self.k_rrc_enc = k_rrc_enc
        self.as_ciph_algo = ciph_algo
        self.as_integ_algo = integ_algo

        # Configure SRB1 PDCP with derived keys: integrity enabled, ciphering NOT yet enabled for Complete
        if self.srb1_pdcp:
            self.srb1_pdcp.set_security(
                key_int=self.k_rrc_int,
                key_enc=self.k_rrc_enc,
                enable_integrity=True,
                enable_ciphering=False,
                enable_tx_ciphering=False,
                enable_rx_ciphering=False,
            )

        # Build SecurityModeComplete
        complete_rrc = encode_rrc_security_mode_complete(tx_id=tx_id)

        # Transmit via SRB1 (integrity protected, NOT ciphered)
        pdcp_pdu = self.srb1_pdcp.send(complete_rrc) if self.srb1_pdcp else complete_rrc

        # TS 38.331 §5.3.4.3: Activate ciphering (both TX and RX) immediately after generating Complete PDU,
        # before transmitting over air to avoid race condition with gNB DL messages per Review 36 §5.1
        if self.srb1_pdcp:
            self.srb1_pdcp.ciphering_enabled = True
            self.srb1_pdcp.tx_ciphering_enabled = True
            self.srb1_pdcp.rx_ciphering_enabled = True

        self.as_security_active = True
        self.as_security_failed = False

        now_ms = self.clock.now_ms() if self.clock else 0
        if self.trace_callback:
            ev = make_trace_event(
                run_id=self.run_id,
                ts_sim_ms=now_ms,
                src=f"UE#{self.ue_id}",
                dst=f"gNB#{self.pci}",
                iface="Uu",
                proto="nr-rrc",
                channel="nr-rrc.ul.dcch",
                name="SecurityModeComplete",
                kind="msg",
                raw_hex=complete_rrc.hex(),
                plain_hex=complete_rrc.hex(),
            )
            self.trace_callback(ev)

        if self.air_client:
            self.air_client.send({
                "msg_type": "UL_DCCH_MESSAGE",
                "ue_id": self.ue_id,
                "pci": self.pci,
                "c_rnti": self.c_rnti,
                "channel": "nr-rrc.ul.dcch",
                "pdcp_pdu": pdcp_pdu.hex(),
            })
        logger.info(
            f"UE {self.ue_id}: Sent SecurityModeComplete (tx_id={tx_id}). "
            f"AS Security activated (ciph={ciph_algo}, integ={integ_algo})."
        )

    def _on_registered(self) -> None:
        self.fgmm_state = "5GMM-REGISTERED"
        if self._t3510_timer_handle is not None:
            if self.clock:
                try:
                    self.clock.cancel(self._t3510_timer_handle)
                except Exception:
                    pass
            self._t3510_timer_handle = None
        if self.nas and getattr(self.nas, "fiveg_guti", None):
            self.fiveg_guti = self.nas.fiveg_guti

    def _on_deregistered(self) -> None:
        self.fgmm_state = "5GMM-DEREGISTERED"
        if self._t3510_timer_handle is not None and self.clock:
            try:
                self.clock.cancel(self._t3510_timer_handle)
            except Exception:
                pass
            self._t3510_timer_handle = None

    def _handle_rrc_reconfiguration(self, decoded: Dict[str, Any]) -> None:
        """Handle incoming RRCReconfiguration (TS 38.331 §5.3.5).

        1. Configures SRB2 (BEARER = 1, COUNT = 0) with current AS keys.
        2. Transmits RRCReconfigurationComplete over SRB1.
        3. Forwards dedicated NAS messages (Registration Accept) to NAS layer.
        """
        tx_id = decoded.get("tx_id", 1)
        srb_ids = decoded.get("srb_ids", [])
        dedicated_nas = decoded.get("dedicated_nas_list", [])
        logger.info(f"UE {self.ue_id}: Handling RRCReconfiguration (tx_id={tx_id}, srbs={srb_ids})")
        if decoded.get("meas_config"):
            self.meas_config = decoded["meas_config"]
            self.a3_entering_timestamp = None
            logger.info(f"UE {self.ue_id}: Stored meas_config from RRCReconfiguration")

        # 0. Check for Handover (reconfigurationWithSync) per TS 38.331 §5.3.5.3
        sync_cfg = decoded.get("reconfiguration_with_sync")
        if sync_cfg:
            target_pci = sync_cfg.get("target_pci", self.pci)
            new_c_rnti = sync_cfg.get("new_c_rnti", self.c_rnti)
            logger.info(
                f"UE {self.ue_id}: Executing Handover to target PCI={target_pci}, new C-RNTI=0x{new_c_rnti:04x}"
            )
            old_k_gnb = getattr(self, "k_gnb", None)
            if old_k_gnb is None and getattr(self, "nas", None):
                old_k_gnb = getattr(self.nas, "k_gnb", None)

            if old_k_gnb:
                nr_arfcn = getattr(self, "nr_arfcn", 600000)
                base_key = old_k_gnb
                k_amf = getattr(self, "k_amf", None) or (getattr(self.nas, "k_amf", None) if getattr(self, "nas", None) else None)
                ncc = sync_cfg.get("ncc")
                if ncc is not None and k_amf is not None:
                    from emu5g.crypto.kdf import derive_nh
                    base_key = getattr(self, "nh", None) or derive_nh(k_amf, old_k_gnb)
                    self.nh = base_key
                    self.ncc = ncc
                k_gnb_star = derive_k_gnb_star(base_key, target_pci, nr_arfcn)
                self.k_gnb = k_gnb_star
                self.k_rrc_enc = derive_k_rrc_enc(k_gnb_star, 2)
                self.k_rrc_int = derive_k_rrc_int(k_gnb_star, 2)
                self.k_up_enc = derive_k_up_enc(k_gnb_star, 2)
                self.k_up_int = derive_k_up_int(k_gnb_star, 2)
                logger.info(f"UE {self.ue_id}: Derived target K_gNB* and new AS keys for PCI={target_pci}")

            self.pci = target_pci
            self.c_rnti = new_c_rnti
            self.tc_rnti = new_c_rnti
            if self.air_client:
                if hasattr(self.air_client, "update_pci"):
                    self.air_client.update_pci(target_pci)
                else:
                    self.air_client.pci = target_pci
                    self.air_client.send({"msg_type": "UPDATE_PCI", "pci": target_pci})

            # Re-initialize SRB1 and SRB2 with new security keys
            self.srb1_pdcp = PdcpEntity(rb_id=1, is_srb=True, entity_side="ue")
            self.srb1_pdcp.set_security(
                key_int=self.k_rrc_int,
                key_enc=self.k_rrc_enc,
                enable_integrity=True,
                enable_ciphering=True,
                enable_tx_ciphering=True,
                enable_rx_ciphering=True,
            )
            self.srb2_pdcp = PdcpEntity(rb_id=2, is_srb=True, entity_side="ue")
            self.srb2_pdcp.set_security(
                key_int=self.k_rrc_int,
                key_enc=self.k_rrc_enc,
                enable_integrity=True,
                enable_ciphering=True,
                enable_tx_ciphering=True,
                enable_rx_ciphering=True,
            )
            self.as_security_active = True

            if getattr(self, "pdu_manager", None):
                self.pdu_manager.configure_drb1(pdu_session_id=1, drb_id=1, k_gnb=self.k_gnb)

            if getattr(self, "on_handover_complete", None):
                try:
                    self.on_handover_complete(target_pci, new_c_rnti)
                except Exception:
                    pass

        # 1. Setup SRB2 if requested
        if 2 in srb_ids and getattr(self, "srb2_pdcp", None) is None:
            self.srb2_pdcp = PdcpEntity(rb_id=2, is_srb=True, entity_side="ue")
            # TS 38.323 §5.9: BEARER = SRB ID - 1 = 1
            # Initial COUNT = 0
            self.srb2_pdcp.set_security(
                key_int=self.k_rrc_int,
                key_enc=self.k_rrc_enc,
                enable_integrity=True,
                enable_ciphering=True,
                enable_tx_ciphering=True,
                enable_rx_ciphering=True,
            )
            logger.info(f"UE {self.ue_id}: Initialized SRB2 PDCP entity (bearer=1, count=0)")

        # Setup DRB1 / DRB2 if requested
        drb_ids = decoded.get("drb_ids", [])
        k_gnb_cur = getattr(self, "k_gnb", None) or (getattr(self.nas, "k_gnb", None) if self.nas else None)
        if 1 in drb_ids:
            if getattr(self, "pdu_manager", None):
                self.pdu_manager.configure_drb1(pdu_session_id=1, drb_id=1, k_gnb=k_gnb_cur)
        if 2 in drb_ids:
            if getattr(self, "pdu_manager", None):
                sdap_cfgs = decoded.get("sdap_configs", [])
                pdu_id_val = sdap_cfgs[0].get("pdu-Session", 1) if sdap_cfgs else 1
                self.pdu_manager.configure_drb2(pdu_session_id=pdu_id_val, drb_id=2, k_gnb=k_gnb_cur, qfi=2)
        for rel_drb in decoded.get("drb_to_release_list", []):
            if rel_drb == 2 and getattr(self, "pdu_manager", None):
                self.pdu_manager.release_drb2(drb_id=2)

        # 1.5 Configure DRB1 on pdu_manager if present
        if getattr(self, "pdu_manager", None):
            drb_id = decoded.get("drb_id", 1)
            pdu_id = decoded.get("pdu_session_id", 1)
            if decoded.get("drb_id") or decoded.get("pdu_session_id") or decoded.get("drb_to_add_mod_list"):
                k_gnb = getattr(self, "k_gnb", None)
                if not k_gnb and self.nas:
                    k_gnb = getattr(self.nas, "k_gnb", None)
                self.pdu_manager.configure_drb1(pdu_session_id=pdu_id, drb_id=drb_id, k_gnb=k_gnb)

        # 2. Transmit RRCReconfigurationComplete over SRB1 (TS 38.331 §5.3.5.3)
        comp_rrc = encode_rrc_reconfiguration_complete(tx_id=tx_id)
        pdcp_pdu = self.srb1_pdcp.send(comp_rrc) if self.srb1_pdcp else comp_rrc

        now_ms = self.clock.now_ms() if self.clock else 0
        if self.trace_callback:
            ev = make_trace_event(
                run_id=self.run_id,
                ts_sim_ms=now_ms,
                src=f"UE#{self.ue_id}",
                dst=f"gNB#{self.pci}",
                iface="Uu",
                proto="nr-rrc",
                channel="nr-rrc.ul.dcch",
                name="RRCReconfigurationComplete",
                kind="msg",
                raw_hex=comp_rrc.hex(),
                plain_hex=comp_rrc.hex(),
            )
            self.trace_callback(ev)

        if self.air_client:
            self.air_client.send({
                "msg_type": "UL_DCCH_MESSAGE",
                "ue_id": self.ue_id,
                "pci": self.pci,
                "c_rnti": self.c_rnti,
                "channel": "nr-rrc.ul.dcch",
                "pdcp_pdu": pdcp_pdu.hex(),
            })
        logger.info(f"UE {self.ue_id}: Sent RRCReconfigurationComplete (tx_id={tx_id})")

        # 3. Process dedicated NAS messages (Registration Accept)
        for nas_item in dedicated_nas:
            if not nas_item or len(nas_item) < 2:
                continue
            sec_hdr = nas_item[1] & 0x0F
            # Bẫy bảo mật: UE không nhận Accept bản rõ (bỏ, WARNING)
            if sec_hdr == 0:
                logger.warning(
                    f"UE {self.ue_id}: Discarding unprotected Registration Accept NAS message per TS 24.501 §4.4.4.2"
                )
                continue
            if self.nas:
                self.nas.handle_dl_nas(nas_item)

    def _handle_ue_capability_enquiry(self, decoded_enquiry: Dict[str, Any]) -> None:
        """Handle incoming UECapabilityEnquiry and respond with UECapabilityInformation (TS 38.331 §5.6.1)."""
        tx_id = decoded_enquiry.get("tx_id", 1)
        rat_types = decoded_enquiry.get("rat_types", ["nr", "eutra-nr", "eutra"])
        logger.info(f"UE {self.ue_id}: Handling UECapabilityEnquiry (tx_id={tx_id}, rat_types={rat_types})")
        config_path = getattr(self, "capability_config_path", "data/ue_capability.yaml")
        try:
            containers = build_ue_capability_containers(config_path=config_path, rat_types=rat_types)
            rrc_pdu = encode_rrc_ue_capability_information(tx_id=tx_id, containers=containers)

            pdcp_pdu = self.srb1_pdcp.send(rrc_pdu) if self.srb1_pdcp else rrc_pdu

            now_ms = self.clock.now_ms() if self.clock else 0
            if self.trace_callback:
                ev = make_trace_event(
                    run_id=self.run_id,
                    ts_sim_ms=now_ms,
                    src=f"UE#{self.ue_id}",
                    dst=f"gNB#{self.pci}",
                    iface="Uu",
                    proto="nr-rrc",
                    channel="nr-rrc.ul.dcch",
                    name="UECapabilityInformation",
                    kind="msg",
                    raw_hex=rrc_pdu.hex(),
                    plain_hex=rrc_pdu.hex(),
                )
                self.trace_callback(ev)

            if self.air_client:
                self.air_client.send({
                    "msg_type": "UL_DCCH_MESSAGE",
                    "ue_id": self.ue_id,
                    "pci": self.pci,
                    "c_rnti": self.c_rnti,
                    "channel": "nr-rrc.ul.dcch",
                    "pdcp_pdu": pdcp_pdu.hex(),
                })
            logger.info(f"UE {self.ue_id}: Sent UECapabilityInformation (tx_id={tx_id}, {len(containers)} containers)")
        except Exception as e:
            logger.error(f"UE {self.ue_id}: Error processing UECapabilityEnquiry: {e}")

    def _send_security_mode_failure(self, tx_id: int = 1) -> None:
        """Transmit RRC SecurityModeFailure unprotected (TS 38.331 §5.3.4.3)."""
        self.as_security_failed = True
        self.as_security_active = False
        self.k_rrc_int = None
        self.k_rrc_enc = None
        self.as_ciph_algo = None
        self.as_integ_algo = None

        fail_rrc = encode_rrc_security_mode_failure(tx_id=tx_id)

        # Unprotected transmission per specification: MAC-I = 0x00000000, unencrypted
        # Continue using configuration used prior to reception of SMC (integrity & ciphering disabled)
        if self.srb1_pdcp:
            self.srb1_pdcp.integrity_enabled = False
            self.srb1_pdcp.ciphering_enabled = False
            self.srb1_pdcp.tx_ciphering_enabled = False
            self.srb1_pdcp.rx_ciphering_enabled = False
            pdcp_pdu = self.srb1_pdcp.send(fail_rrc)
            self.srb1_pdcp.set_security(
                key_int=None,
                key_enc=None,
                enable_integrity=False,
                enable_ciphering=False,
                enable_tx_ciphering=False,
                enable_rx_ciphering=False,
            )
        else:
            pdcp_pdu = fail_rrc

        now_ms = self.clock.now_ms() if self.clock else 0
        if self.air_client:
            self.air_client.send({
                "msg_type": "UL_DCCH_MESSAGE",
                "ue_id": self.ue_id,
                "pci": self.pci,
                "c_rnti": self.c_rnti,
                "channel": "nr-rrc.ul.dcch",
                "pdcp_pdu": pdcp_pdu.hex(),
            })

        if self.trace_callback:
            ev = make_trace_event(
                run_id=self.run_id,
                ts_sim_ms=now_ms,
                src=f"UE#{self.ue_id}",
                dst=f"gNB#{self.pci}",
                iface="Uu",
                proto="nr-rrc",
                channel="nr-rrc.ul.dcch",
                name="SecurityModeFailure",
                kind="msg",
                raw_hex=fail_rrc.hex(),
                plain_hex=fail_rrc.hex(),
            )
            self.trace_callback(ev)

        logger.warning(f"UE {self.ue_id}: Sent SecurityModeFailure (unprotected) for tx_id={tx_id}")

    def send_ul_information_transfer(self, dedicated_nas: bytes) -> bytes:
        """Encode and send ULInformationTransfer on SRB2 (or SRB1 if SRB2 not established) carrying dedicated NAS (TS 38.331 §6.2.2)."""
        if self.state != STATE_RRC_CONNECTED:
            raise ConnectionError(f"UE {self.ue_id}: Not in RRC_CONNECTED")

        # TS 38.331 §6.2.2: Signalling radio bearer: SRB2 or SRB1 (only if SRB2 not established yet)
        if getattr(self, "srb2_pdcp", None) is not None:
            active_pdcp = self.srb2_pdcp
            srb_id = 2
        elif self.srb1_pdcp is not None:
            active_pdcp = self.srb1_pdcp
            srb_id = 1
        else:
            raise ConnectionError(f"UE {self.ue_id}: Neither SRB1 nor SRB2 active")

        rrc_pdu = encode_ul_information_transfer(dedicated_nas_bytes=dedicated_nas)
        pdcp_pdu = active_pdcp.send(rrc_pdu)
        self.last_sent_pdcp_pdu = pdcp_pdu

        air_msg = {
            "msg_type": "UL_DCCH_MESSAGE",
            "ue_id": self.ue_id,
            "pci": self.pci,
            "c_rnti": self.c_rnti,
            "channel": "nr-rrc.ul.dcch",
            "pdcp_pdu": pdcp_pdu.hex(),
        }
        if srb_id != 1:
            air_msg["srb_id"] = srb_id
        if self.air_client:
            self.air_client.send(air_msg)

        now_ms = self.clock.now_ms() if self.clock else 0
        if self.trace_callback:
            ev = make_trace_event(
                run_id=self.run_id,
                ts_sim_ms=now_ms,
                src=f"UE#{self.ue_id}",
                dst=f"gNB#{self.pci}",
                iface="Uu",
                proto="nr-rrc",
                channel="nr-rrc.ul.dcch",
                name="ULInformationTransfer",
                kind="msg",
                raw_hex=rrc_pdu.hex(),
                plain_hex=rrc_pdu.hex(),
            )
            self.trace_callback(ev)

        return rrc_pdu

    def _handle_rrc_release(self, decoded_rel: Dict[str, Any]) -> None:
        """Handle incoming RRCRelease message per TS 38.331 §5.3.8."""
        sc = decoded_rel.get("suspend_config")
        red = decoded_rel.get("redirected_carrier_info")
        if red is not None:
            self.redirected_carrier_info = red
        now_ms = self.clock.now_ms() if self.clock else 0
        if sc is not None:
            self.inactive_as_context = {
                "k_gnb": getattr(self, "k_gnb", None),
                "k_rrc_int": getattr(self, "k_rrc_int", None),
                "k_rrc_enc": getattr(self, "k_rrc_enc", None),
                "k_up_int": getattr(self, "k_up_int", None),
                "k_up_enc": getattr(self, "k_up_enc", None),
                "c_rnti": self.c_rnti,
                "pci": self.pci,
                "cell_id": getattr(self, "cell_id", 1),
                "short_i_rnti": sc.get("short_i_rnti"),
                "full_i_rnti": sc.get("full_i_rnti"),
                "ran_paging_cycle": sc.get("ran_paging_cycle"),
                "t380": sc.get("t380"),
                "next_hop_chaining_count": sc.get("next_hop_chaining_count", 0),
            }
            self.state = "RRC_INACTIVE"
            logger.info(f"UE {self.ue_id}: Entered RRC_INACTIVE (shortI-RNTI=0x{sc.get('short_i_rnti', 0):06x})")
            if self.trace_callback:
                self.trace_callback(make_trace_event(
                    run_id=self.run_id,
                    ts_sim_ms=now_ms,
                    src=f"UE#{self.ue_id}",
                    dst=f"gNB#{self.pci}",
                    iface="Uu",
                    name="RRC_INACTIVE",
                    kind="state",
                    state="RRC_INACTIVE",
                ))
        else:
            self.state = STATE_RRC_IDLE
            self.c_rnti = None
            self.srb1_pdcp = None
            self.srb2_pdcp = None
            self.drb1_pdcp = None
            self.as_security_active = False
            logger.info(f"UE {self.ue_id}: Entered RRC_IDLE per RRCRelease without suspendConfig")
            if getattr(self, "logged_meas_config", None) is not None:
                self._start_logged_mdt_timer()
            if red is not None and callable(self.on_eps_fallback_callback):
                self.on_eps_fallback_callback("redirection", red)
            if self.trace_callback:
                self.trace_callback(make_trace_event(
                    run_id=self.run_id,
                    ts_sim_ms=now_ms,
                    src=f"UE#{self.ue_id}",
                    dst=f"gNB#{self.pci}",
                    iface="Uu",
                    name="RRC_IDLE",
                    kind="state",
                    state="RRC_IDLE",
                ))

    def send_rrc_resume_request(self, resume_cause: str = "mo-Data") -> bytes:
        """Construct and initiate RRCResumeRequest over UL-CCCH (TS 38.331 §5.3.13)."""
        if not hasattr(self, "inactive_as_context") or not self.inactive_as_context:
            raise RuntimeError(f"UE {self.ue_id}: Cannot send RRCResumeRequest without inactive AS context")

        k_rrc_int = self.inactive_as_context["k_rrc_int"]
        pci = self.inactive_as_context["pci"]
        cell_id = self.inactive_as_context.get("cell_id", 1)
        c_rnti = self.inactive_as_context["c_rnti"]
        short_irnti = self.inactive_as_context["short_i_rnti"]

        resume_mac_i = compute_resume_mac_i(
            k_rrc_int=k_rrc_int,
            pci=pci,
            cell_id=cell_id,
            c_rnti=c_rnti,
        )
        req_bytes = encode_rrc_resume_request(
            short_i_rnti=short_irnti,
            resume_mac_i=resume_mac_i,
            resume_cause=resume_cause,
        )
        self.msg3_bytes = req_bytes
        now_ms = self.clock.now_ms() if self.clock else 0
        if self.trace_callback:
            self.trace_callback(make_trace_event(
                run_id=self.run_id,
                ts_sim_ms=now_ms,
                src=f"UE#{self.ue_id}",
                dst=f"gNB#{self.pci}",
                iface="Uu",
                proto="nr-rrc",
                channel="nr-rrc.ul.ccch",
                name="RRCResumeRequest",
                kind="msg",
                raw_hex=req_bytes.hex(),
            ))

        self.rach_controller.start_rach(msg3_sdu=req_bytes)
        return req_bytes

    def send_rrc_resume_complete(self, tx_id: int = 1) -> bytes:
        """Transmit RRCResumeComplete over SRB1 (TS 38.331 §5.3.13)."""
        rc_bytes = encode_rrc_resume_complete(tx_id=tx_id, selected_plmn_id=1)
        if self.srb1_pdcp:
            pdcp_pdu = self.srb1_pdcp.send(rc_bytes)
        else:
            pdcp_pdu = rc_bytes

        now_ms = self.clock.now_ms() if self.clock else 0
        if self.trace_callback:
            self.trace_callback(make_trace_event(
                run_id=self.run_id,
                ts_sim_ms=now_ms,
                src=f"UE#{self.ue_id}",
                dst=f"gNB#{self.pci}",
                iface="Uu",
                proto="nr-rrc",
                channel="nr-rrc.ul.dcch",
                name="RRCResumeComplete",
                kind="msg",
                raw_hex=rc_bytes.hex(),
            ))

        if self.air_client:
            self.air_client.send({
                "msg_type": "UL_DCCH_MESSAGE",
                "ue_id": self.ue_id,
                "pci": self.pci,
                "c_rnti": self.c_rnti,
                "channel": "nr-rrc.ul.dcch",
                "pdcp_pdu": pdcp_pdu.hex(),
            })
        return rc_bytes


    def update_radio_measurements(
        self,
        serving_pci: int,
        serving_rsrp_dbm: float,
        neighbor_measurements: Optional[List[Dict[str, Any]]] = None,
        serving_rsrq_db: Optional[float] = None,
        serving_sinr_db: Optional[float] = None,
        eutra_neighbor_measurements: Optional[List[Dict[str, Any]]] = None,
        scell_measurements: Optional[List[Dict[str, Any]]] = None,
        current_time_ms: Optional[int] = None,
    ) -> Optional[bytes]:
        """Update L3-filtered measurements and evaluate 3GPP Measurement Events (TS 38.331 §5.5.3, §5.5.4).
        
        Supported events:
        - Event A1: Serving becomes better than threshold (M_s - Hys > Thresh).
        - Event A2: Serving becomes worse than threshold (M_s + Hys < Thresh).
        - Event A3: Neighbour becomes offset better than SpCell (M_n - Hys > M_p + Off).
        - Event A4: Neighbour becomes better than threshold (M_n - Hys > Thresh).
        - Event A5: SpCell becomes worse than Thresh1 and Neighbour better than Thresh2.
        - Event A6: Neighbour becomes offset better than SCell (M_n - Hys > M_scell + Off).
        - Event B1: Inter-RAT neighbour becomes better than threshold (M_eutra - Hys > Thresh).
        - Event B2: PCell becomes worse than Thresh1 and Inter-RAT neighbour better than Thresh2.
        """
        if neighbor_measurements is None:
            neighbor_measurements = []
        if eutra_neighbor_measurements is None:
            eutra_neighbor_measurements = []
        if scell_measurements is None:
            scell_measurements = []

        now_ms = current_time_ms if current_time_ms is not None else (self.clock.now_ms() if self.clock else 0)

        # 1. Apply L3 filter
        a = (0.5) ** (self.l3_filter_k / 4.0)
        if serving_pci not in self.filtered_rsrp:
            self.filtered_rsrp[serving_pci] = float(serving_rsrp_dbm)
        else:
            self.filtered_rsrp[serving_pci] = (1.0 - a) * self.filtered_rsrp[serving_pci] + a * float(serving_rsrp_dbm)
        m_p = self.filtered_rsrp[serving_pci]

        filtered_neighbors = []
        for neigh in neighbor_measurements:
            n_pci = neigh.get("pci", 0)
            n_raw_rsrp = float(neigh.get("rsrp_dbm", -140.0))
            if n_pci not in self.filtered_rsrp:
                self.filtered_rsrp[n_pci] = n_raw_rsrp
            else:
                self.filtered_rsrp[n_pci] = (1.0 - a) * self.filtered_rsrp[n_pci] + a * n_raw_rsrp
            m_n = self.filtered_rsrp[n_pci]
            filtered_neighbors.append({
                "pci": n_pci,
                "rsrp_dbm": m_n,
                "rsrq_db": neigh.get("rsrq_db"),
                "sinr_db": neigh.get("sinr_db"),
            })

        filtered_eutra = []
        for neigh in eutra_neighbor_measurements:
            n_pci = neigh.get("pci", 0)
            n_raw_rsrp = float(neigh.get("rsrp_dbm", -140.0))
            if n_pci not in self.filtered_rsrp:
                self.filtered_rsrp[n_pci] = n_raw_rsrp
            else:
                self.filtered_rsrp[n_pci] = (1.0 - a) * self.filtered_rsrp[n_pci] + a * n_raw_rsrp
            m_n = self.filtered_rsrp[n_pci]
            filtered_eutra.append({
                "pci": n_pci,
                "rsrp_dbm": m_n,
                "rsrq_db": neigh.get("rsrq_db"),
                "sinr_db": neigh.get("sinr_db"),
            })

        filtered_scells = []
        for sc in scell_measurements:
            sc_pci = sc.get("pci", 0)
            sc_raw_rsrp = float(sc.get("rsrp_dbm", -140.0))
            if sc_pci not in self.filtered_rsrp:
                self.filtered_rsrp[sc_pci] = sc_raw_rsrp
            else:
                self.filtered_rsrp[sc_pci] = (1.0 - a) * self.filtered_rsrp[sc_pci] + a * sc_raw_rsrp
            filtered_scells.append({
                "pci": sc_pci,
                "rsrp_dbm": self.filtered_rsrp[sc_pci],
            })

        # 2. Parse active event config from meas_config
        event_name = "eventA3"
        event_dict: Dict[str, Any] = {}
        meas_id = 1
        ttt_ms = 320

        if self.meas_config:
            rep_list = self.meas_config.get("reportConfigToAddModList", [])
            for rep in rep_list:
                rc = rep.get("reportConfig", ())
                if rc:
                    rc_dict = rc[1]
                    rt = rc_dict.get("reportType", ())
                    if rt and rt[0] == "eventTriggered":
                        ev = rt[1].get("eventId", ())
                        if ev:
                            event_name = ev[0]
                            event_dict = ev[1]
                            ttt_str = event_dict.get("timeToTrigger", "ms320")
                            if isinstance(ttt_str, str) and ttt_str.startswith("ms"):
                                try:
                                    ttt_ms = int(ttt_str[2:])
                                except ValueError:
                                    ttt_ms = 320
            meas_id_list = self.meas_config.get("measIdToAddModList", [])
            if meas_id_list:
                meas_id = meas_id_list[0].get("measId", 1)

        # 3. Evaluate event condition
        hys_db = float(event_dict.get("hysteresis", 2)) / 2.0
        condition_met = False
        triggering_nr_neighbors: List[Dict[str, Any]] = []
        triggering_eutra_neighbors: List[Dict[str, Any]] = []

        if event_name == "eventA1":
            thresh = float(event_dict.get("a1-Threshold", ("rsrp", 76))[1]) - 156.0
            condition_met = (m_p - hys_db) > thresh

        elif event_name == "eventA2":
            thresh = float(event_dict.get("a2-Threshold", ("rsrp", 61))[1]) - 156.0
            condition_met = (m_p + hys_db) < thresh

        elif event_name == "eventA3":
            off = float(event_dict.get("a3-Offset", ("rsrp", 2))[1])
            triggering_nr_neighbors = [
                n for n in filtered_neighbors
                if (n["rsrp_dbm"] - hys_db) > (m_p + off)
            ]
            condition_met = len(triggering_nr_neighbors) > 0

        elif event_name == "eventA4":
            thresh = float(event_dict.get("a4-Threshold", ("rsrp", 81))[1]) - 156.0
            triggering_nr_neighbors = [
                n for n in filtered_neighbors
                if (n["rsrp_dbm"] - hys_db) > thresh
            ]
            condition_met = len(triggering_nr_neighbors) > 0

        elif event_name == "eventA5":
            thresh1 = float(event_dict.get("a5-Threshold1", ("rsrp", 66))[1]) - 156.0
            thresh2 = float(event_dict.get("a5-Threshold2", ("rsrp", 81))[1]) - 156.0
            triggering_nr_neighbors = [
                n for n in filtered_neighbors
                if (n["rsrp_dbm"] - hys_db) > thresh2
            ]
            condition_met = (m_p + hys_db < thresh1) and (len(triggering_nr_neighbors) > 0)

        elif event_name == "eventA6":
            off = float(event_dict.get("a6-Offset", ("rsrp", 2))[1])
            m_scell = filtered_scells[0]["rsrp_dbm"] if filtered_scells else m_p
            triggering_nr_neighbors = [
                n for n in filtered_neighbors
                if (n["rsrp_dbm"] - hys_db) > (m_scell + off)
            ]
            condition_met = len(triggering_nr_neighbors) > 0

        elif event_name == "eventB1":
            thresh = float(event_dict.get("b1-ThresholdEUTRA", ("rsrp", 60))[1]) - 140.0
            triggering_eutra_neighbors = [
                n for n in filtered_eutra
                if (n["rsrp_dbm"] - hys_db) > thresh
            ]
            condition_met = len(triggering_eutra_neighbors) > 0

        elif event_name == "eventB2":
            thresh1 = float(event_dict.get("b2-Threshold1", ("rsrp", 66))[1]) - 156.0
            thresh2 = float(event_dict.get("b2-Threshold2EUTRA", ("rsrp", 60))[1]) - 140.0
            triggering_eutra_neighbors = [
                n for n in filtered_eutra
                if (n["rsrp_dbm"] - hys_db) > thresh2
            ]
            condition_met = (m_p + hys_db < thresh1) and (len(triggering_eutra_neighbors) > 0)

        # 4. Handle entering timestamp and Time-to-Trigger
        if condition_met:
            if self.a3_entering_timestamp is None:
                self.a3_entering_timestamp = now_ms
                logger.info(f"UE {self.ue_id}: {event_name} entering condition met at t={now_ms} ms")
            if now_ms - self.a3_entering_timestamp >= ttt_ms:
                logger.info(f"UE {self.ue_id}: {event_name} triggered after TTT={ttt_ms} ms at t={now_ms} ms!")
                report_bytes = self._send_measurement_report(
                    meas_id=meas_id,
                    serv_pci=serving_pci,
                    serv_rsrp_dbm=m_p,
                    serv_rsrq_db=serving_rsrq_db,
                    serv_sinr_db=serving_sinr_db,
                    triggering_neighbors=triggering_nr_neighbors,
                    triggering_eutra_neighbors=triggering_eutra_neighbors,
                )
                self.a3_entering_timestamp = now_ms + 1000000
                return report_bytes
        else:
            if self.a3_entering_timestamp is not None:
                logger.info(f"UE {self.ue_id}: {event_name} condition interrupted at t={now_ms} ms; resetting timer")
                self.a3_entering_timestamp = None

        # Evaluate out-of-sync / in-sync for RLF monitoring (TS 38.133 / TS 38.331)
        if self.state == STATE_RRC_CONNECTED:
            if m_p < -125.0:
                self.handle_out_of_sync()
            else:
                self.handle_in_sync()

        return None

    def _send_measurement_report(
        self,
        meas_id: int,
        serv_pci: int,
        serv_rsrp_dbm: float,
        serv_rsrq_db: Optional[float],
        serv_sinr_db: Optional[float],
        triggering_neighbors: Optional[List[Dict[str, Any]]] = None,
        triggering_eutra_neighbors: Optional[List[Dict[str, Any]]] = None,
    ) -> bytes:
        """Encode and transmit MeasurementReport over SRB1/SRB2 with PDCP security (TS 38.331 §5.5.5)."""
        loc_coords = getattr(self, "pos", (100.0, 200.0))
        rrc_pdu = encode_measurement_report(
            meas_id=meas_id,
            serv_pci=serv_pci,
            serv_rsrp_dbm=serv_rsrp_dbm,
            serv_rsrq_db=serv_rsrq_db,
            serv_sinr_db=serv_sinr_db,
            neigh_meas_list=triggering_neighbors,
            eutra_neigh_meas_list=triggering_eutra_neighbors,
            location_coords=loc_coords,
        )

        target_pdcp = self.srb1_pdcp
        srb_id = 1

        pdcp_pdu = target_pdcp.send(rrc_pdu) if target_pdcp else rrc_pdu

        if self.air_client:
            self.air_client.send({
                "msg_type": "UL_DCCH_MESSAGE",
                "ue_id": self.ue_id,
                "pci": self.pci,
                "c_rnti": self.c_rnti,
                "srb_id": srb_id,
                "channel": "nr-rrc.ul.dcch",
                "pdcp_pdu": pdcp_pdu.hex(),
            })

        self.measurement_reports_sent.append({
            "meas_id": meas_id,
            "serv_pci": serv_pci,
            "serv_rsrp_dbm": serv_rsrp_dbm,
            "neigh_meas_list": triggering_neighbors,
            "eutra_neigh_meas_list": triggering_eutra_neighbors,
            "ts_sim_ms": self.clock.now_ms() if self.clock else 0,
        })
        return rrc_pdu

    def trigger_periodic_registration(self) -> Optional[bytes]:
        """Trigger NAS Periodic Registration Updating from RRC layer."""
        if self.nas:
            return self.nas.initiate_periodic_registration()
        return None

    def trigger_mobility_registration(self, new_tac: Optional[bytes] = None) -> Optional[bytes]:
        """Trigger NAS Mobility Registration Updating from RRC layer."""
        if self.nas:
            return self.nas.initiate_mobility_registration(new_tac)
        return None

    def check_and_update_tracking_area(self, new_tac: bytes) -> Optional[bytes]:
        """Check if new_tac is in current TAI list. If not, trigger Mobility Registration."""
        self.current_tac = new_tac
        known_tacs = set()
        if self.nas and getattr(self.nas, "tai_list", None):
            for item in self.nas.tai_list:
                for t in item.get("tacs", []):
                    tac_bytes = t.to_bytes(3, "big") if isinstance(t, int) else t
                    known_tacs.add(tac_bytes)

        if known_tacs and new_tac not in known_tacs:
            logger.info(f"UE {self.ue_id}: New TAC {new_tac.hex()} not in TAI list; triggering Mobility Registration")
            return self.trigger_mobility_registration(new_tac)
        return None

    def handle_out_of_sync(self) -> None:
        """Handle out-of-sync indication from PHY (TS 38.331 §5.3.10)."""
        if self.state != STATE_RRC_CONNECTED:
            return
        if self._t310_timer_handle is not None:
            return
        self.n310_counter += 1
        if self.n310_counter >= self.n310_max:
            logger.warning(
                f"UE {self.ue_id}: Reached N310={self.n310_counter} out-of-sync indications; starting T310 ({self.t310_ms} ms)"
            )
            now_ms = self.clock.now_ms() if self.clock else 0
            if self.clock:
                self._t310_timer_handle = self.clock.call_at(
                    now_ms + self.t310_ms,
                    self._on_t310_expired,
                )
            if self.trace_callback:
                self.trace_callback(make_trace_event(
                    run_id=self.run_id,
                    ts_sim_ms=now_ms,
                    src=f"UE#{self.ue_id}",
                    dst=f"gNB#{self.pci}",
                    iface="Uu",
                    name="T310_START",
                    kind="event",
                ))

    def handle_in_sync(self) -> None:
        """Handle in-sync indication from PHY (TS 38.331 §5.3.10)."""
        if self.state != STATE_RRC_CONNECTED:
            return
        self.n310_counter = 0
        if self._t310_timer_handle is not None:
            self.n311_counter += 1
            if self.n311_counter >= self.n311_max:
                logger.info(
                    f"UE {self.ue_id}: Received N311={self.n311_counter} in-sync indication; stopping T310"
                )
                if self.clock and self._t310_timer_handle:
                    self.clock.cancel(self._t310_timer_handle)
                self._t310_timer_handle = None
                self.n311_counter = 0
                now_ms = self.clock.now_ms() if self.clock else 0
                if self.trace_callback:
                    self.trace_callback(make_trace_event(
                        run_id=self.run_id,
                        ts_sim_ms=now_ms,
                        src=f"UE#{self.ue_id}",
                        dst=f"gNB#{self.pci}",
                        iface="Uu",
                        name="T310_STOP",
                        kind="event",
                    ))

    def _on_t310_expired(self) -> None:
        """Handle T310 expiry: declare Radio Link Failure and initiate re-establishment."""
        self._t310_timer_handle = None
        if self.state != STATE_RRC_CONNECTED:
            return
        self.rlf_declared = True
        self.rlf_count += 1
        now_ms = self.clock.now_ms() if self.clock else 0
        logger.warning(
            f"UE {self.ue_id}: Timer T310 expired at t={now_ms} ms! Declaring Radio Link Failure (RLF)."
        )
        if self.trace_callback:
            self.trace_callback(make_trace_event(
                run_id=self.run_id,
                ts_sim_ms=now_ms,
                src=f"UE#{self.ue_id}",
                dst=f"gNB#{self.pci}",
                iface="Uu",
                name="RadioLinkFailure",
                kind="event",
                state="RLF",
            ))
        # TS 38.331 §5.3.7.2: If suitable cell is currently available, initiate reestablishment.
        # Otherwise wait for cell selection upon receiving suitable broadcast or measurements.
        serv_rsrp = self.latest_cell_rsrp.get(self.pci) if getattr(self, "latest_cell_rsrp", None) else None
        if serv_rsrp is None or serv_rsrp >= -120.0:
            self.initiate_rrc_reestablishment()

    def initiate_rrc_reestablishment(
        self,
        target_cell: Optional[int] = None,
        target_pci: Optional[int] = None,
        cause: str = "otherFailure",
    ) -> bytes:
        """Construct and transmit RRCReestablishmentRequest over UL-CCCH (TS 38.331 §5.3.7)."""
        tgt_cell = target_cell or getattr(self, "cell_id", 1)
        tgt_pci = target_pci or self.pci

        short_mac_i = compute_short_mac_i(
            k_rrc_int=self.k_rrc_int or b"\x00" * 16,
            pci=self.pci,
            cell_id=tgt_cell,
            c_rnti=self.c_rnti or 0,
        )
        req_bytes = encode_rrc_reestablishment_request(
            c_rnti=self.c_rnti or 0,
            phys_cell_id=self.pci,
            short_mac_i=short_mac_i,
            cause=cause,
        )
        self.reestablishment_context = {
            "source_c_rnti": self.c_rnti,
            "source_pci": self.pci,
            "target_cell_id": tgt_cell,
            "target_pci": tgt_pci,
            "short_mac_i": short_mac_i,
        }
        self.pci = tgt_pci
        self.msg3_bytes = req_bytes
        self.state = STATE_WAIT_MSG4
        now_ms = self.clock.now_ms() if self.clock else 0

        # Start T301 guard timer
        if self.clock:
            if self._t301_timer_handle:
                self.clock.cancel(self._t301_timer_handle)
            self._t301_timer_handle = self.clock.call_at(
                now_ms + self.t301_ms,
                self._on_t301_expired,
            )

        if self.trace_callback:
            self.trace_callback(make_trace_event(
                run_id=self.run_id,
                ts_sim_ms=now_ms,
                src=f"UE#{self.ue_id}",
                dst=f"gNB#{tgt_pci}",
                iface="Uu",
                proto="nr-rrc",
                channel="nr-rrc.ul.ccch",
                name="RRCReestablishmentRequest",
                kind="msg",
                raw_hex=req_bytes.hex(),
            ))

        if self.rach_controller:
            self.rach_controller.pci = tgt_pci
            self.rach_controller.start_rach(msg3_sdu=req_bytes)

        return req_bytes

    def _on_t301_expired(self) -> None:
        """Handle T301 expiry: transition to RRC_IDLE."""
        self._t301_timer_handle = None
        if self.state == STATE_WAIT_MSG4 and self.reestablishment_context:
            logger.warning(f"UE {self.ue_id}: Timer T301 expired during reestablishment; going to RRC_IDLE")
            self.state = STATE_RRC_IDLE
            self.reestablishment_context = None

    def send_rrc_reestablishment_complete(self, tx_id: int = 0) -> bytes:
        """Transmit RRCReestablishmentComplete over SRB1 (TS 38.331 §5.3.7)."""
        rec_bytes = encode_rrc_reestablishment_complete(rrc_trans_id=tx_id)
        if self.srb1_pdcp:
            pdcp_pdu = self.srb1_pdcp.send(rec_bytes)
        else:
            pdcp_pdu = rec_bytes

        now_ms = self.clock.now_ms() if self.clock else 0
        if self.trace_callback:
            self.trace_callback(make_trace_event(
                run_id=self.run_id,
                ts_sim_ms=now_ms,
                src=f"UE#{self.ue_id}",
                dst=f"gNB#{self.pci}",
                iface="Uu",
                proto="nr-rrc",
                channel="nr-rrc.ul.dcch",
                name="RRCReestablishmentComplete",
                kind="msg",
                raw_hex=rec_bytes.hex(),
            ))

        if self.air_client:
            self.air_client.send({
                "msg_type": "UL_DCCH_MESSAGE",
                "ue_id": self.ue_id,
                "pci": self.pci,
                "c_rnti": self.c_rnti,
                "channel": "nr-rrc.ul.dcch",
                "pdcp_pdu": pdcp_pdu.hex(),
            })
        return rec_bytes

    def _start_t3517(self) -> None:
        """Start T3517 service request timer (TS 24.501 §5.6.1.5, 15 s)."""
        self._cancel_t3517()
        self.service_request_aborted = False
        now_ms = self.clock.now_ms() if self.clock else 0
        if self.clock:
            self._t3517_timer_handle = self.clock.call_at(
                now_ms + self.t3517_ms,
                self._on_t3517_expired,
            )
        if self.trace_callback:
            self.trace_callback(make_trace_event(
                run_id=self.run_id,
                ts_sim_ms=now_ms,
                src=f"UE#{self.ue_id}",
                dst="AMF",
                iface="N1",
                name="T3517 started",
                kind="timer",
            ))

    def _cancel_t3517(self) -> None:
        """Cancel T3517 service request timer."""
        if self._t3517_timer_handle is not None and self.clock:
            try:
                self.clock.cancel(self._t3517_timer_handle)
            except Exception:
                pass
        self._t3517_timer_handle = None

    def _on_t3517_expired(self) -> None:
        """Callback when T3517 expires (TS 24.501 §5.6.1.5): abort service request, no retransmission."""
        self._t3517_timer_handle = None
        now_ms = self.clock.now_ms() if self.clock else 0
        logger.warning(f"UE {self.ue_id}: Timer T3517 expired at t={now_ms} ms; aborting service request procedure")
        self.service_request_aborted = True
        if self.trace_callback:
            self.trace_callback(make_trace_event(
                run_id=self.run_id,
                ts_sim_ms=now_ms,
                src=f"UE#{self.ue_id}",
                dst="AMF",
                iface="N1",
                name="T3517 expired",
                kind="timer",
            ))


    def _parse_logging_interval_ms(self, val: str) -> int:
        if isinstance(val, str) and val.startswith("ms"):
            try:
                return max(50, int(val[2:]))
            except ValueError:
                pass
        return 1280

    def _parse_logging_duration_ms(self, val: str) -> int:
        if isinstance(val, str) and val.startswith("min"):
            try:
                return int(val[3:]) * 60 * 1000
            except ValueError:
                pass
        return 600000

    def _cancel_logged_mdt_timer(self) -> None:
        if self._logged_mdt_timer_handle is not None and self.clock is not None:
            try:
                self.clock.cancel(self._logged_mdt_timer_handle)
            except Exception:
                pass
            self._logged_mdt_timer_handle = None

    def _start_logged_mdt_timer(self) -> None:
        self._cancel_logged_mdt_timer()
        if not self.clock or not hasattr(self.clock, "call_later"):
            return
        if self.state != STATE_RRC_IDLE or self.logged_meas_config is None:
            return
        self._logged_mdt_start_ms = self.clock.now_ms()
        interval_ms = self._parse_logging_interval_ms(
            self.logged_meas_config.get("logging_interval", "ms1280")
        )
        self._logged_mdt_timer_handle = self.clock.call_later(interval_ms, self._on_logged_mdt_tick)

    def _on_logged_mdt_tick(self) -> None:
        self._logged_mdt_timer_handle = None
        if self.state != STATE_RRC_IDLE or self.logged_meas_config is None or not self.clock:
            return
        interval_ms = self._parse_logging_interval_ms(
            self.logged_meas_config.get("logging_interval", "ms1280")
        )
        duration_ms = self._parse_logging_duration_ms(
            self.logged_meas_config.get("logging_duration", "min10")
        )
        now_ms = self.clock.now_ms()
        start_ms = self._logged_mdt_start_ms if self._logged_mdt_start_ms is not None else now_ms
        rel_ts = max(0, int(now_ms - start_ms))
        if rel_ts > duration_ms:
            return
        rsrp_val = getattr(self, "latest_cell_rsrp", {}).get(self.pci, -85.0)
        self.record_logged_measurement(
            x=self.pos[0],
            y=self.pos[1],
            rsrp=float(rsrp_val),
            rsrq=-10.0,
            rel_ts=rel_ts,
        )
        if rel_ts + interval_ms <= duration_ms:
            self._logged_mdt_timer_handle = self.clock.call_later(interval_ms, self._on_logged_mdt_tick)

    def record_logged_measurement(
        self,
        x: float,
        y: float,
        rsrp: float = -85.0,
        rsrq: float = -10.0,
        rel_ts: int = 1000,
    ) -> None:
        """Record a Logged MDT measurement point in RRC_IDLE (TS 37.320 / TS 38.331)."""
        self.pos = (float(x), float(y))
        entry = {
            "relative_timestamp_ms": rel_ts,
            "x": float(x),
            "y": float(y),
            "rsrp_dbm": float(rsrp),
            "rsrq_db": float(rsrq),
        }
        self.logged_measurements.append(entry)
        logger.info(f"UE {self.ue_id}: Logged MDT point recorded: {entry}")

    def send_ue_information_response(self, tx_id: int = 1) -> bytes:
        """Transmit UEInformationResponse carrying logged MDT reports over SRB1 (TS 38.331 5.3.10.3)."""
        self._cancel_logged_mdt_timer()
        now_ms = self.clock.now_ms() if self.clock else 0
        rrc_pdu = encode_ue_information_response(
            tx_id=tx_id,
            log_meas_list=self.logged_measurements,
        )
        target_pdcp = self.srb1_pdcp
        pdcp_pdu = target_pdcp.send(rrc_pdu) if target_pdcp else rrc_pdu
        if self.trace_callback:
            self.trace_callback({
                "proto": "nr-rrc",
                "channel": "nr-rrc.ul.dcch",
                "src": f"ue{self.ue_id}",
                "dst": f"gnb{self.pci}",
                "raw_hex": rrc_pdu.hex(),
                "ts_sim_ms": now_ms,
                "name": "UEInformationResponse",
                "rrc_type": "ul-dcch",
            })
        if self.air_client:
            self.air_client.send({
                "msg_type": "UL_DCCH_MESSAGE",
                "ue_id": self.ue_id,
                "pci": self.pci,
                "c_rnti": self.c_rnti,
                "srb_id": 1,
                "pdcp_pdu": pdcp_pdu.hex(),
            })
        self.logged_measurements.clear()
        return rrc_pdu
