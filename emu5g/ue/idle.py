"""UE Idle Mode and Cell Selection Controller (Task T0.6).

Handles:
- System information reception (MIB, SIB1) from Air or gNB.
- Resilient untrusted data decoding (malformed packets logged with WARNING and discarded).
- S-criterion cell selection evaluation per 3GPP TS 38.304 §5.2.3.2.
- State machine: Camped Normally vs Any-Cell Selection (TS 38.304 §4.1 / §5.2.8).
- Emission of TraceEvent (kind='calc') capturing step-by-step S-criterion evaluation.
"""

from binascii import unhexlify
import logging
from typing import Any, Callable, Dict, Optional, Tuple
import uuid
import yaml

from emu5g.common.simclock import LocalClock
from emu5g.common.trace import make_trace_event
from emu5g.radio.channel import measure
from emu5g.rrc.cell_reselection import (
    CellReselectionManager,
    calculate_r_criterion,
    parse_q_hyst,
    parse_q_offset,
)
from emu5g.rrc.cell_selection import (
    STATE_ANY_CELL_SELECTION,
    STATE_CAMPED_NORMALLY,
    check_s_criterion,
)
from emu5g.rrc.nr_broadcast import decode_mib, decode_sib1, derive_full_sfn
from emu5g.rrc.nr_rrc_ccch import parse_t300_ms
from emu5g.ue.rrc_conn import UeRrcConnController

logger = logging.getLogger(__name__)

MAX_BROADCAST_PAYLOAD_BYTES = 65536
SELECTION_WINDOW_MS = 160


class UeIdleController:
    """Manages UE Idle mode cell selection and S-criterion verification."""

    def __init__(
        self,
        ue_id: str,
        clock: LocalClock,
        position: Tuple[float, float] = (0.0, 0.0),
        trace_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
        run_id: Optional[str] = None,
        always_measure_intra_freq: bool = False,
        always_measure_neighbors: bool = False,
    ):
        self.ue_id = ue_id
        self.clock = clock
        self.position = position
        self.trace_callback = trace_callback
        self.run_id = run_id or str(uuid.uuid4())

        self.power_class_dbm: float = 23.0
        try:
            with open("radio_config.yaml", "r", encoding="utf-8") as f:
                cfg = yaml.safe_load(f) or {}
                if "ue" in cfg and "power_class_dbm" in cfg["ue"]:
                    self.power_class_dbm = float(cfg["ue"]["power_class_dbm"])
        except Exception:
            pass

        self.state: str = STATE_ANY_CELL_SELECTION
        self.camped_cell_id: Optional[str] = None
        self.camped_pci: Optional[int] = None
        self.camped_start_time_ms: Optional[int] = None
        self.last_srxlev: Optional[float] = None
        self.latest_full_sfn: Optional[int] = None

        # Selection window (160 ms virtual time per Review 16 §5.2 / Review 17 §5.4 / Review 18 §5.2)
        self.SELECTION_WINDOW_MS = SELECTION_WINDOW_MS
        self._selection_window_active: bool = False
        self._selection_window_start_ms: Optional[int] = None
        self._best_initial_srxlev: float = -999.0
        self._candidate_cells: Dict[str, Tuple[float, int]] = {}

        # Per-cell broadcast cache: cell_id -> dict with latest mib, sib1, sib2, sib3, rsrp
        self._cell_cache: Dict[str, Dict[str, Any]] = {}

        # Cell reselection manager per TS 38.304 §5.2.4.6
        self.reselection_mgr = CellReselectionManager(
            ue_id=self.ue_id,
            clock=self.clock,
            get_position=lambda: self.position,
            trace_callback=self.trace_callback,
            on_reselect=self._on_cell_reselected,
            run_id=self.run_id,
            always_measure_intra_freq=always_measure_intra_freq,
            always_measure_neighbors=always_measure_neighbors,
        )

    def _on_initial_selection_window_expired(self) -> None:
        """Callback when the initial 160 ms selection window expires."""
        self._selection_window_active = False
        self._best_initial_srxlev = -999.0
        old_state = self.state

        # Re-evaluate all candidate cells with latest cache state (barred, fresh measure())
        try:
            m_res = measure(self.ue_id, self.position, cfg="radio_config.yaml")
        except Exception:
            m_res = {}
        valid_candidates = {}
        for cell_id in list(self._candidate_cells.keys()):
            cache = self._cell_cache.get(cell_id, {})
            if cell_id in m_res and isinstance(m_res[cell_id], dict):
                cache["rsrp_dbm"] = float(m_res[cell_id].get("rsrp", cache.get("rsrp_dbm", -140.0)))
                if "rsrq" in m_res[cell_id]:
                    cache["rsrq_db"] = float(m_res[cell_id]["rsrq"])
            suitable, s_rxlev = self.evaluate_cell(cell_id, update_state=False)
            if suitable:
                valid_candidates[cell_id] = (s_rxlev, self._cell_cache.get(cell_id, {}).get("pci", 1))

        if valid_candidates:
            # Pick suitable candidate with highest Srxlev per TS 38.304 §5.2.3.2
            best_cell_id, (best_srxlev, best_pci) = max(
                valid_candidates.items(), key=lambda it: it[1][0]
            )
            self.state = STATE_CAMPED_NORMALLY
            self.camped_cell_id = best_cell_id
            self.camped_pci = best_pci
            self.camped_start_time_ms = self.clock.now_ms()
            self.last_srxlev = best_srxlev
            logger.info(
                f"UE {self.ue_id}: Initial cell selection window closed: selected {best_cell_id} "
                f"(PCI {best_pci}, Srxlev={best_srxlev:.2f}). State -> {STATE_CAMPED_NORMALLY}"
            )
            if self.trace_callback and old_state != self.state:
                state_ev = make_trace_event(
                    run_id=self.run_id,
                    ts_sim_ms=self.clock.now_ms(),
                    src=self.ue_id,
                    dst=best_cell_id,
                    kind="state",
                    name="RRC State Change",
                    proto="nr-rrc",
                    iface="Uu",
                    ue=self.ue_id,
                    state={"old_state": old_state, "new_state": self.state},
                    cell_id=best_cell_id,
                )
                try:
                    self.trace_callback(state_ev)
                except Exception as e:
                    logger.error(f"Error in trace_callback: {e}")
        else:
            self.state = STATE_ANY_CELL_SELECTION
            self.camped_cell_id = None
            self.camped_pci = None
            logger.info(f"UE {self.ue_id}: Initial cell selection window closed with 0 suitable cells.")
        self._candidate_cells.clear()

    def _on_cell_reselected(self, new_cell_id: str, new_pci: int) -> None:
        """Callback triggered when Treselection completes successfully."""
        old_cell = self.camped_cell_id
        self.camped_cell_id = new_cell_id
        self.camped_pci = new_pci
        self.camped_start_time_ms = self.clock.now_ms()
        self.state = STATE_CAMPED_NORMALLY
        logger.info(
            f"UE {self.ue_id}: Cell Reselection complete: {old_cell} -> {new_cell_id} (PCI {new_pci}) "
            f"at t={self.camped_start_time_ms} ms"
        )
        cb = self.trace_callback
        if cb is not None:
            reselect_ev = make_trace_event(
                run_id=self.run_id,
                ts_sim_ms=self.camped_start_time_ms,
                src=self.ue_id,
                dst=new_cell_id,
                kind="state",
                name=f"Cell Reselection to {new_cell_id}",
                proto="nr-rrc",
                iface="Uu",
                ue=self.ue_id,
                state=STATE_CAMPED_NORMALLY,
                cell_id=new_cell_id,
            )
            try:
                cb(reselect_ev)
            except Exception as e:
                logger.error(f"Error in trace_callback: {e}")

    def set_position(self, pos: Tuple[float, float]) -> None:
        """Update UE spatial coordinates in meters and re-evaluate reselection if camped."""
        self.position = pos
        if self.state == STATE_CAMPED_NORMALLY:
            self.evaluate_reselection()

    def handle_broadcast_message(self, msg: Dict[str, Any]) -> bool:
        """Process incoming broadcast message from Air.

        Untrusted payload parsing:
        - If raw_hex is corrupt or decode fails, logs WARNING and safely returns False.
        - Validates size limit.
        - Validates PCI in 0..1007.
        - Classifies strictly by channel (nr-rrc.bcch.bch or nr-rrc.bcch.dl.sch).

        Returns:
            True if message was valid and processed; False if discarded or malformed.
        """
        pci = msg.get("pci")
        if not isinstance(pci, int) or not (0 <= pci <= 1007):
            logger.warning(f"UE {self.ue_id}: Discarding broadcast message with invalid PCI: {pci!r}")
            return False

        source_id = msg.get("source_id", "unknown")
        raw_hex = msg.get("raw_hex", "")
        proto = msg.get("proto", "")
        channel = msg.get("channel", "")

        if not raw_hex:
            logger.warning(f"UE {self.ue_id}: Discarding empty broadcast from {source_id}")
            return False

        if len(raw_hex) > MAX_BROADCAST_PAYLOAD_BYTES * 2:
            logger.warning(f"UE {self.ue_id}: Broadcast payload exceeds size limit from {source_id}")
            return False

        try:
            raw_bytes = unhexlify(raw_hex)
        except Exception as e:
            logger.warning(f"UE {self.ue_id}: Corrupted hex in broadcast from {source_id}: {e}")
            return False

        if source_id not in self._cell_cache:
            self._cell_cache[source_id] = {
                "cell_id": source_id,
                "pci": pci,
                "cell_barred": "notBarred",
                "q_rxlevmin_field": None,
                "rsrp_dbm": msg.get("rsrp_dbm", -140.0),
            }
        cache = self._cell_cache[source_id]
        cache["pci"] = pci

        # Qrxlevmeas must come from channel.measure() according to UE position (P74)
        try:
            m_res = measure(self.ue_id, self.position, cfg="radio_config.yaml")
            cell_m = m_res.get(source_id, m_res) if isinstance(m_res, dict) else m_res
            if isinstance(cell_m, dict):
                cache["rsrp_dbm"] = float(cell_m.get("rsrp", -140.0))
                cache["rsrq_db"] = float(cell_m.get("rsrq", -30.0))
            else:
                cache["rsrp_dbm"] = float(cell_m)
        except Exception as e:
            logger.warning(f"UE {self.ue_id}: Failed to measure channel for {source_id}: {e}")

        # Decode based strictly on channel
        if channel == "nr-rrc.bcch.bch":
            try:
                mib_val = decode_mib(raw_bytes)
                mib_inner = mib_val["message"][1]
                sfn_msb = mib_inner["systemFrameNumber"][0]
                cell_barred = mib_inner.get("cellBarred", "notBarred")
                cache["sfn_msb"] = sfn_msb
                cache["cell_barred"] = cell_barred
                if cell_barred == "barred":
                    self._candidate_cells.pop(source_id, None)

                # Derive full SFN using 4 LSBs from virtual time
                now_ms = self.clock.now_ms()
                self.latest_full_sfn = derive_full_sfn(sfn_msb, now_ms)
                logger.debug(
                    f"UE {self.ue_id}: Received MIB from {source_id}: SFN MSB={sfn_msb}, "
                    f"derived full SFN={self.latest_full_sfn}, cellBarred={cell_barred}"
                )
            except Exception as e:
                logger.warning(f"UE {self.ue_id}: Failed to decode MIB from {source_id}: {e}")
                return False

        elif channel == "nr-rrc.bcch.dl.sch":
            try:
                val = decode_sib1(raw_bytes)
                choice_type = val["message"][1][0]
                if choice_type == "systemInformationBlockType1":
                    sib1_inner = val["message"][1][1]
                    q_rxlevmin = sib1_inner["cellSelectionInfo"]["q-RxLevMin"]
                    cache["q_rxlevmin_field"] = q_rxlevmin
                    cache["q_qualmin_db"] = sib1_inner["cellSelectionInfo"].get("q-QualMin")
                    cache["t300"] = sib1_inner.get("ue-TimersAndConstants", {}).get("t300")
                    freq_ul = (
                        sib1_inner.get("servingCellConfigCommon", {})
                        .get("uplinkConfigCommon", {})
                        .get("frequencyInfoUL", {})
                    )
                    cache["p-Max"] = freq_ul.get("p-Max")
                    logger.debug(
                        f"UE {self.ue_id}: Received SIB1 from {source_id}: "
                        f"q-RxLevMin={q_rxlevmin}, p-Max={cache.get('p-Max')}"
                    )
                elif choice_type == "systemInformation":
                    si_inner = val["message"][1][1]
                    sib_list = si_inner.get("criticalExtensions", (None, {}))[1].get("sib-TypeAndInfo", [])
                    for item in sib_list:
                        sib_name, sib_data = item[0], item[1]
                        if sib_name == "sib2":
                            cache["q_hyst"] = sib_data.get("cellReselectionInfoCommon", {}).get("q-Hyst", "dB2")
                            cache["t_reselection_nr"] = sib_data.get("intraFreqCellReselectionInfo", {}).get("t-ReselectionNR", 1)
                            cache["s_intrasearch_p"] = sib_data.get("intraFreqCellReselectionInfo", {}).get("s-IntraSearchP")
                        elif sib_name == "sib3":
                            cache["intra_freq_neigh_cell_list"] = sib_data.get("intraFreqNeighCellList", [])
                    logger.debug(f"UE {self.ue_id}: Received SystemInformation from {source_id}")
            except Exception as e:
                logger.warning(f"UE {self.ue_id}: Failed to decode SIB1 from {source_id}: {e}")
                return False
        else:
            logger.warning(f"UE {self.ue_id}: Discarding message on unhandled channel: {channel!r}")
            return False

        # If both MIB (or default) and SIB1 are available, evaluate S-criterion
        if cache.get("q_rxlevmin_field") is not None:
            if self.state == STATE_CAMPED_NORMALLY and not self._selection_window_active:
                if source_id == self.camped_cell_id:
                    self.evaluate_cell(source_id)
                self.evaluate_reselection()
            else:
                # Initial cell selection window: wait up to SELECTION_WINDOW_MS to pick strongest
                if not self._selection_window_active:
                    self._selection_window_active = True
                    self._selection_window_start_ms = self.clock.now_ms()
                    self._best_initial_srxlev = -999.0
                    self.clock.call_at(
                        self._selection_window_start_ms + self.SELECTION_WINDOW_MS,
                        self._on_initial_selection_window_expired,
                    )
                self.evaluate_cell(source_id)

        return True

    def evaluate_cell(
        self,
        cell_id: str,
        rsrp_override: Optional[float] = None,
        q_rxlevmin_override: Optional[int] = None,
        cell_barred_override: Optional[str] = None,
        update_state: bool = True,
    ) -> Tuple[bool, float]:
        """Evaluate S-criterion for a candidate cell and update UE state.

        Args:
            cell_id: Target cell identifier (e.g. 'gnb1').
            rsrp_override: Optional explicit RSRP in dBm.
            q_rxlevmin_override: Optional explicit q-RxLevMin field value.
            cell_barred_override: Optional explicit cellBarred status.

        Returns:
            Tuple of (is_suitable: bool, s_rxlev: float).
        """
        cache = self._cell_cache.get(cell_id, {})
        rsrp = rsrp_override if rsrp_override is not None else cache.get("rsrp_dbm", -140.0)
        q_min = q_rxlevmin_override if q_rxlevmin_override is not None else cache.get("q_rxlevmin_field", -60)
        barred = cell_barred_override if cell_barred_override is not None else cache.get("cell_barred", "notBarred")
        rsrq = cache.get("rsrq_db")
        q_qual = cache.get("q_qualmin_db")

        p_max_val = cache.get("p-Max")
        if p_max_val is not None:
            p_compensation = max(float(p_max_val) - float(self.power_class_dbm), 0.0)
        else:
            p_compensation = 0.0

        suitable, s_rxlev, details = check_s_criterion(
            rsrp_meas_dbm=rsrp,
            q_rxlevmin_field=q_min,
            cell_barred=barred,
            p_compensation_db=p_compensation,
            rsrq_meas_db=rsrq,
            q_qualmin_db=q_qual,
        )

        details["ue_id"] = self.ue_id
        details["cell_id"] = cell_id
        details["ts_sim_ms"] = self.clock.now_ms()

        # Emit TraceEvent for sequence diagram calculation visualization
        if self.trace_callback:
            trace_ev = {
                **make_trace_event(
                    run_id=self.run_id,
                    ts_sim_ms=self.clock.now_ms(),
                    src=self.ue_id,
                    dst=cell_id,
                    kind="calc",
                    name="S-Criterion Evaluation",
                    proto="nr-rrc",
                    iface="Uu",
                    ue=self.ue_id,
                    calc=details,
                )
            }
            try:
                self.trace_callback(trace_ev)
            except Exception as e:
                logger.error(f"Error in trace_callback: {e}")

        if not update_state:
            return suitable, s_rxlev

        # If selection window is active, do not camp in the window; store candidate for selection when window closes
        if self._selection_window_active:
            if suitable:
                pci_val = cache.get("pci", 1)
                self._candidate_cells[cell_id] = (s_rxlev, pci_val)
            else:
                self._candidate_cells.pop(cell_id, None)
            return suitable, s_rxlev

        old_state = self.state
        self.last_srxlev = s_rxlev
        if suitable:
            if self.camped_cell_id != cell_id:
                self.camped_start_time_ms = self.clock.now_ms()
            self.state = STATE_CAMPED_NORMALLY
            self.camped_cell_id = cell_id
            self.camped_pci = cache.get("pci", 1)
            logger.info(
                f"UE {self.ue_id}: Cell {cell_id} suitable (Srxlev={s_rxlev:.2f} > 0, barred={barred}). "
                f"State -> {STATE_CAMPED_NORMALLY}"
            )
        else:
            if self.camped_cell_id == cell_id:
                self.camped_cell_id = None
                self.camped_pci = None
                self.camped_start_time_ms = None
                self.state = STATE_ANY_CELL_SELECTION
                self.reselection_mgr.cancel_timer()
            elif self.camped_cell_id is None:
                self.state = STATE_ANY_CELL_SELECTION
                self.reselection_mgr.cancel_timer()
            logger.info(
                f"UE {self.ue_id}: Cell {cell_id} not suitable (Srxlev={s_rxlev:.2f}, barred={barred}). "
                f"State -> {self.state}"
            )

        if self.trace_callback and old_state != self.state:
            state_ev = make_trace_event(
                run_id=self.run_id,
                ts_sim_ms=self.clock.now_ms(),
                src=self.ue_id,
                dst=cell_id,
                kind="state",
                name="RRC State Change",
                proto="nr-rrc",
                iface="Uu",
                ue=self.ue_id,
                state={"old_state": old_state, "new_state": self.state},
                cell_id=self.camped_cell_id,
            )
            try:
                self.trace_callback(state_ev)
            except Exception as e:
                logger.error(f"Error in trace_callback: {e}")

        return suitable, s_rxlev

    def evaluate_reselection(
        self, measurements_override: Optional[Dict[str, float]] = None
    ) -> Optional[str]:
        """Evaluate cell reselection criteria per TS 38.304 §5.2.4.6."""
        if self.state != STATE_CAMPED_NORMALLY or not self.camped_cell_id:
            return None
        return self.reselection_mgr.evaluate(
            serving_cell_id=self.camped_cell_id,
            cell_cache=self._cell_cache,
            camped_start_time_ms=self.camped_start_time_ms,
            measurements_override=measurements_override,
        )

    def start_rrc_setup(
        self,
        establishment_cause: str = "mo-Signalling",
        send_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
        air_client: Optional[Any] = None,
    ) -> UeRrcConnController:
        """Trigger RRC connection setup from camped state (Task T1.1)."""
        if self.state != STATE_CAMPED_NORMALLY or not self.camped_cell_id:
            raise RuntimeError(
                f"Cannot start RRC setup: UE {self.ue_id} not camped normally (state={self.state})"
            )

        t300_str = self._cell_cache.get(self.camped_cell_id, {}).get("t300")
        if not t300_str:
            logger.error(f"UE {self.ue_id}: Camped cell {self.camped_cell_id} SIB1 missing t300")
            raise ValueError(f"Camped cell {self.camped_cell_id} SIB1 missing t300")
        rrc = UeRrcConnController(
            ue_id=self.ue_id,
            clock=self.clock,
            pci=self.camped_pci or 1,
            t300_ms=parse_t300_ms(t300_str),
            air_client=air_client or getattr(self, "air_client", None),
            send_callback=send_callback,
            trace_callback=self.trace_callback,
            run_id=self.run_id,
        )
        self.rrc_conn = rrc
        rrc.ra_response_window_ms = rrc.rach_controller.ra_response_window_ms
        rrc.preamble_trans_max = rrc.rach_controller.preamble_trans_max
        rrc.start_connection(establishment_cause=establishment_cause)
        return rrc

