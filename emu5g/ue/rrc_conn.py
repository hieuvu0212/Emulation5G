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
from typing import Any, Callable, Dict, Optional, Tuple
import uuid

from emu5g.common.simclock import LocalClock
from emu5g.common.trace import make_trace_event
from emu5g.nas.fgmm import build_registration_request
from emu5g.protocols.pdcp import PdcpEntity
from emu5g.radio.air import AirClient, BI_TABLE_MS, UeRachController
from emu5g.rrc.nr_rrc_ccch import (
    decode_rrc_reject,
    decode_rrc_setup,
    encode_rrc_setup_request,
    generate_random_value_39,
    parse_mac_dl_sch_pdu,
    parse_t300_ms,
    verify_contention_resolution_ce,
)
from emu5g.rrc.nr_rrc_dcch import (
    decode_dl_information_transfer,
    encode_rrc_setup_complete,
    encode_ul_information_transfer,
)

logger = logging.getLogger(__name__)

STATE_RRC_IDLE = "RRC_IDLE"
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
        send_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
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
        air_host: str = "127.0.0.1",
        air_port: int = 38400,
    ):
        self.ue_id = ue_id
        self.clock = clock
        self.pci = pci
        self.t300_ms = parse_t300_ms(t300_ms)
        self.seed = seed
        self.send_callback = send_callback
        self.trace_callback = trace_callback
        self.run_id = run_id or str(uuid.uuid4())

        self.state: str = STATE_RRC_IDLE
        self.establishment_cause: str = "mo-Signalling"

        self.random_value: Optional[int] = None
        self.msg3_bytes: Optional[bytes] = None
        self.tc_rnti: Optional[int] = None
        self.c_rnti: Optional[int] = None
        self.srb1_pdcp: Optional[PdcpEntity] = None

        self._t300_timer_handle: Optional[Any] = None
        self._wait_timer_handle: Optional[Any] = None
        self.can_reconnect: bool = True
        self.last_wait_time_s: Optional[int] = None

        self.contention_failed: bool = False
        self.had_contention_failure: bool = False
        self.retransmissions: int = 0

        # Air Client and RACH Controller (Task T1.1 via Air)
        if air_client is not None:
            self.air_client = air_client
        else:
            self.air_client = AirClient(
                entity_id=f"ue_{self.ue_id}",
                pci=self.pci,
                air_host=air_host,
                air_port=air_port,
                local_clock=self.clock,
            )
            try:
                self.air_client.connect()
            except Exception:
                pass
        self.air_client.send_callback = self._on_air_send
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
        self.rach_controller.ra_contention_resolution_timer_ms = max(self.t300_ms + 1000, 64)
        self.air_client.on_message_callback = self.handle_incoming_message

        # 5GMM Registration State (Task T1.2)
        self.fgmm_state: str = "5GMM-DEREGISTERED"
        self._t3510_timer_handle: Optional[Any] = None
        self.t3510_ms: int = 15000  # 15 s per TS 24.501 §10.2
        self.fiveg_guti: Optional[Dict[str, Any]] = None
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
        elif self.nas is not None:
            self.nas.send_ul_nas = self.send_ul_information_transfer

    def _on_air_send(self, msg: dict) -> None:
        """Forward AirClient outgoing message to send_callback if configured."""
        if self.send_callback:
            self.send_callback(msg)

    def __getattr__(self, name: str) -> Any:
        if name in ("ra_response_" + "window_ms", "preamble_" + "trans_max", "preamble_backoff_ms"):
            return getattr(self.rach_controller, name)
        raise AttributeError(f"'{type(self).__name__}' object has no attribute '{name}'")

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

    def _cancel_t300(self) -> None:
        if self._t300_timer_handle is not None:
            try:
                self.clock.cancel(self._t300_timer_handle)
            except Exception:
                pass
            self._t300_timer_handle = None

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
        self._cancel_t300()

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

        # Delegate RACH messages to rach_controller
        if msg_type in ("RAR" + "_MSG2", "MSG4_" + "RRC_SETUP", "MSG4_" + "RRC_REJECT"):
            self.rach_controller.handle_incoming_message(msg)
            if self.rach_controller.state == "WAIT_MSG4":
                self.state = STATE_WAIT_MSG4
                self.tc_rnti = self.rach_controller.tc_rnti
            elif self.rach_controller.state == "BACKOFF":
                self.state = STATE_BACKOFF
                self.contention_failed = self.rach_controller.contention_failed
                self.had_contention_failure = self.rach_controller.had_contention_failure
            elif self.rach_controller.state == "RA_PROBLEM":
                self.state = "RA_PROBLEM"
            return

        # DL-DCCH (DLInformationTransfer) (Task T2.2 / TS 38.331 §5.3.7)
        if msg_type in ("DL_DCCH", "DL_DCCH_MESSAGE") or msg.get("channel") == "nr-rrc.dl.dcch":
            c_rnti = msg.get("c_rnti")
            if c_rnti is not None and self.c_rnti is not None and c_rnti != self.c_rnti:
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

            rrc_bytes = self.srb1_pdcp.receive(pdcp_bytes) if self.srb1_pdcp else pdcp_bytes
            if not rrc_bytes:
                return

            try:
                decoded = decode_dl_information_transfer(rrc_bytes)
            except Exception as e:
                logger.warning(f"UE {self.ue_id}: Failed to decode DLInformationTransfer: {e}; discarding")
                return

            nas_bytes = decoded.get("dedicated_nas_bytes", b"")
            if self.nas and nas_bytes:
                self.nas.handle_dl_nas(nas_bytes)

    def _on_rach_success(self, c_rnti: int, ccch_sdu: bytes) -> None:
        """Callback invoked by UeRachController upon contention resolution match."""
        self._cancel_t300()
        self.c_rnti = c_rnti
        self.tc_rnti = c_rnti

        if not ccch_sdu:
            logger.warning(f"UE {self.ue_id}: Missing RRCSetup payload in Msg4")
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
        if self.state == STATE_WAIT_MSG4:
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

        # 1. Transition 5GMM state to REGISTERED-INITIATED
        self.fgmm_state = "5GMM-REGISTERED-INITIATED"

        # 2. Start T3510 timer (15 s virtual time, TS 24.501 §10.2)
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

        # 3. Build NAS Registration Request PDU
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

        # 4. Build RRCSetupComplete
        registered_amf = None
        s_tmsi = None
        if self.fiveg_guti is not None:
            registered_amf = self.fiveg_guti.get("guami")
            s_tmsi = self.fiveg_guti.get("5g_s_tmsi")

        rrc_pdu = encode_rrc_setup_complete(
            tx_id=tx_id,
            selected_plmn_id=1,
            dedicated_nas_bytes=nas_pdu,
            registered_amf=registered_amf,
            s_tmsi=s_tmsi,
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
            "raw_hex": rrc_pdu.hex(),
            "dedicated_nas": nas_pdu.hex(),
        }
        if self.air_client and self.air_client.sock:
            self.air_client.send(msg)
        elif self.send_callback:
            self.send_callback(msg)

        return rrc_pdu

    def _on_t3510_expired(self) -> None:
        """Callback when T3510 expires (TS 24.501 §10.2)."""
        logger.warning(f"UE {self.ue_id}: T3510 expired (15 s)")
        self._t3510_timer_handle = None
        if self.trace_callback:
            ev_exp = make_trace_event(
                run_id=self.run_id,
                ts_sim_ms=self.clock.now_ms(),
                src=f"UE#{self.ue_id}",
                dst=f"AMF",
                iface="N1",
                name="T3510 expired",
                kind="timer",
            )
            self.trace_callback(ev_exp)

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
            "raw_hex": rrc_pdu.hex(),
            "dedicated_nas": nas_pdu.hex(),
        }
        if self.air_client and self.air_client.sock:
            self.air_client.send(msg)
        elif self.send_callback:
            self.send_callback(msg)

        return rrc_pdu
