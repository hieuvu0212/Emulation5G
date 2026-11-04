"""Cell Reselection Criteria Evaluation per 3GPP TS 38.304 §5.2.4.6.

Implements:
- R-criterion:
    Rs = Qmeas,s + Qhyst - Qoffsettemp
    Rn = Qmeas,n - Qoffset - Qoffsettemp
- Neighbor suitability verification (S-criterion: Srxlev > 0 and Squal > 0 if q-QualMin).
- Intra-frequency measurement rules per TS 38.304 §5.2.4.2.
- Reselection timer (Treselection) management via LocalClock:
    Condition Rn > Rs must be continuously satisfied for Treselection seconds.
    UE must have been camped on current serving cell for > 1.0 s.
    If condition is lost, timer is cancelled.
- Emits TraceEvent (kind='calc') capturing Rs, Rn, Qhyst, Qoffset, timer state.
"""

import logging
from typing import Any, Callable, Dict, List, Optional, Tuple
import uuid

from emu5g.common.simclock import LocalClock, TimerHandle
from emu5g.common.trace import make_trace_event
from emu5g.radio.channel import measure
from emu5g.rrc.cell_selection import check_s_criterion

logger = logging.getLogger(__name__)


def parse_q_hyst(val: Any) -> float:
    """Parse q-Hyst from ASN.1 ENUMERATED ('dB0'..'dB24') or numeric value to float dB.

    Per TS 38.304 / TS 38.331:
    ENUMERATED { dB0, dB1, dB2, dB3, dB4, dB5, dB6, dB8, dB10, dB12, dB14, dB16, dB18, dB20, dB22, dB24 }
    """
    if val is None:
        return 0.0
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val).strip()
    if s.lower().startswith("db"):
        return float(s[2:])
    try:
        return float(s)
    except ValueError:
        logger.warning(f"Invalid q-Hyst value {val!r}, defaulting to 0.0 dB")
        return 0.0


def parse_q_offset(val: Any) -> float:
    """Parse q-OffsetCell from ASN.1 ENUMERATED ('dB-24'..'dB24') or numeric value to float dB."""
    if val is None:
        return 0.0
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val).strip()
    if s.lower().startswith("db"):
        return float(s[2:])
    try:
        return float(s)
    except ValueError:
        logger.warning(f"Invalid q-OffsetCell value {val!r}, defaulting to 0.0 dB")
        return 0.0


def calculate_r_criterion(
    rsrp_s_dbm: float,
    q_hyst_db: float,
    rsrp_n_dbm: float,
    q_offset_db: float = 0.0,
    q_offsettemp_db: float = 0.0,
) -> Tuple[float, float, bool]:
    """Calculate R-criterion values for serving and neighbor cells per TS 38.304 §5.2.4.6.

    Rs = Qmeas,s + Qhyst - Qoffsettemp
    Rn = Qmeas,n - Qoffset - Qoffsettemp

    Returns:
        (Rs, Rn, is_better: bool) where is_better is True strictly when Rn > Rs.
    """
    rs = float(rsrp_s_dbm) + float(q_hyst_db) - float(q_offsettemp_db)
    rn = float(rsrp_n_dbm) - float(q_offset_db) - float(q_offsettemp_db)
    # Strictly greater: Rn == Rs is NOT better per TS 38.304 §5.2.4.6
    is_better = rn > rs
    return rs, rn, is_better


class CellReselectionManager:
    """Manages cell reselection evaluation, timers, and state transitions for a UE."""

    def __init__(
        self,
        ue_id: str,
        clock: LocalClock,
        get_position: Callable[[], Tuple[float, float]],
        trace_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
        radio_config_path: str = "radio_config.yaml",
        always_measure_neighbors: bool = False,
        always_measure_intra_freq: bool = False,
        on_reselect: Optional[Callable[[str, int], None]] = None,
        run_id: Optional[str] = None,
    ):
        self.ue_id = ue_id
        self.clock = clock
        self.get_position = get_position
        self.trace_callback = trace_callback
        self.radio_config_path = radio_config_path
        self.always_measure_neighbors = always_measure_neighbors
        self.always_measure_intra_freq = always_measure_intra_freq
        self.on_reselect = on_reselect
        self.run_id = run_id or str(uuid.uuid4())
        self._cached_cells_cfg: Optional[Dict[str, Any]] = None

        # Active timer state
        self.active_timer_target: Optional[str] = None
        self.active_timer_start_ms: Optional[int] = None
        self.active_timer_expiry_ms: Optional[int] = None
        self._timer_handle: Optional[TimerHandle] = None

    def _get_cells_cfg(self) -> Dict[str, Any]:
        if self._cached_cells_cfg is None:
            cells_cfg = {}
            try:
                import yaml
                with open(self.radio_config_path, "r", encoding="utf-8") as f:
                    r_cfg = yaml.safe_load(f)
                cells_cfg = r_cfg.get("cells", {})
            except Exception:
                pass
            self._cached_cells_cfg = cells_cfg
        return self._cached_cells_cfg

    def cancel_timer(self) -> None:
        """Cancel active reselection timer."""
        if self._timer_handle:
            try:
                self._timer_handle.cancel()
            except Exception:
                pass
            self._timer_handle = None
        self.active_timer_target = None
        self.active_timer_start_ms = None
        self.active_timer_expiry_ms = None

    def evaluate(
        self,
        serving_cell_id: str,
        cell_cache: Dict[str, Dict[str, Any]],
        camped_start_time_ms: Optional[int],
        measurements_override: Optional[Dict[str, float]] = None,
    ) -> Optional[str]:
        """Evaluate R-criterion and manage Treselection timer.

        Args:
            serving_cell_id: Identifier of current serving cell (e.g. 'gnb1').
            cell_cache: Cache containing SIB parameters and state for all detected cells.
            camped_start_time_ms: Virtual time timestamp when UE camped on current cell.
            measurements_override: Optional dictionary of {cell_id: rsrp_dbm} for direct testing.

        Returns:
            New cell_id if reselection triggered and completed, else None.
        """
        now_ms = self.clock.now_ms()
        serving_cache = cell_cache.get(serving_cell_id, {})

        # 1. Retrieve channel measurements
        meas_rsrp: Dict[str, float] = {}
        meas_rsrq: Dict[str, Optional[float]] = {}
        if measurements_override is not None:
            for cid, val in measurements_override.items():
                if isinstance(val, dict):
                    meas_rsrp[cid] = float(val.get("rsrp", -140.0))
                    meas_rsrq[cid] = float(val["rsrq"]) if "rsrq" in val else cell_cache.get(cid, {}).get("rsrq_db")
                else:
                    meas_rsrp[cid] = float(val)
                    meas_rsrq[cid] = cell_cache.get(cid, {}).get("rsrq_db")
        else:
            try:
                m_res = measure(self.ue_id, self.get_position(), cfg=self.radio_config_path)
                for cid, cval in m_res.items():
                    if isinstance(cval, dict):
                        meas_rsrp[cid] = float(cval.get("rsrp", -140.0))
                        meas_rsrq[cid] = float(cval["rsrq"]) if "rsrq" in cval else None
                    else:
                        meas_rsrp[cid] = float(cval)
                        meas_rsrq[cid] = None
            except Exception as e:
                logger.warning(f"UE {self.ue_id}: Measure failed during reselection: {e}")
                return None

        if serving_cell_id not in meas_rsrp:
            return None
        rsrp_s = float(meas_rsrp[serving_cell_id])

        # 2. Serving cell SIB parameters
        # SIB2 is required for reselection per TS 38.304 §5.2.4.1
        if "q_hyst" not in serving_cache:
            logger.debug(f"UE {self.ue_id}: Serving cell {serving_cell_id} lacks SIB2 (q_hyst); skipping reselection evaluation")
            return None
        q_hyst = parse_q_hyst(serving_cache.get("q_hyst", "dB2"))
        t_reselection_s = float(serving_cache.get("t_reselection_nr", 1))
        s_intrasearch_p = serving_cache.get("s_intrasearch_p")

        # 3. Serving cell S-criterion (used for intra-freq measurement evaluation and logging)
        q_min_s = serving_cache.get("q_rxlevmin_field", -60)
        barred_s = serving_cache.get("cell_barred", "notBarred")
        s_suitable, s_rxlev_s, _ = check_s_criterion(
            rsrp_meas_dbm=rsrp_s,
            q_rxlevmin_field=q_min_s,
            cell_barred=barred_s,
            rsrq_meas_db=meas_rsrq.get(serving_cell_id),
            q_qualmin_db=serving_cache.get("q_qualmin_db"),
        )

        # 4. Intra-frequency measurement rule (TS 38.304 §5.2.4.2)
        # If Srxlev > SIntraSearchP (s-IntraSearchP * 2 dB), UE may choose not to measure
        if s_intrasearch_p is not None and not self.always_measure_intra_freq and not self.always_measure_neighbors:
            s_intrasearch_db = float(s_intrasearch_p) * 2.0
            if s_rxlev_s > s_intrasearch_db:
                logger.debug(
                    f"UE {self.ue_id}: Srxlev={s_rxlev_s:.2f} > SIntraSearchP={s_intrasearch_db:.2f}; "
                    f"skipping neighbor measurement per TS 38.304 §5.2.4.2"
                )
                self.cancel_timer()
                return None

        # 5. Neighbor evaluation and ranking
        neigh_list = serving_cache.get("intra_freq_neigh_cell_list", [])
        pci_offset_map = {}
        for entry in neigh_list:
            pci = entry.get("physCellId")
            if pci is not None:
                pci_offset_map[int(pci)] = parse_q_offset(entry.get("q-OffsetCell", "dB0"))

        # Filter intra-frequency neighbor candidates using radio config rat & nr_arfcn
        cells_cfg = self._get_cells_cfg()

        serving_rat = cells_cfg.get(serving_cell_id, {}).get("rat") if serving_cell_id in cells_cfg else None
        serving_arfcn = cells_cfg.get(serving_cell_id, {}).get("nr_arfcn") if serving_cell_id in cells_cfg else None

        candidate_cells = []
        for cid in meas_rsrp.keys():
            if cid == serving_cell_id:
                continue
            if serving_rat is not None and serving_arfcn is not None and cid in cells_cfg:
                c_info = cells_cfg[cid]
                if c_info.get("rat") == serving_rat and c_info.get("nr_arfcn") == serving_arfcn:
                    candidate_cells.append(cid)
            elif cid in cell_cache:
                candidate_cells.append(cid)

        if not candidate_cells:
            for cid in cell_cache.keys():
                if cid == serving_cell_id:
                    continue
                if serving_rat is not None and serving_arfcn is not None and cid in cells_cfg:
                    c_info = cells_cfg[cid]
                    if c_info.get("rat") == serving_rat and c_info.get("nr_arfcn") == serving_arfcn:
                        candidate_cells.append(cid)
                else:
                    candidate_cells.append(cid)

        best_target: Optional[str] = None
        best_rn: float = -999.0
        best_rs: float = -999.0

        for neigh_id in candidate_cells:
            if neigh_id not in meas_rsrp:
                continue
            rsrp_n = float(meas_rsrp[neigh_id])
            neigh_cache = cell_cache.get(neigh_id)
            if not neigh_cache:
                continue

            # TS 38.304 §5.2.4.6: Only neighbor cells with decoded MIB and SIB1 fulfilling S-criterion are ranked!
            q_min_n = neigh_cache.get("q_rxlevmin_field")
            barred_n = neigh_cache.get("cell_barred")
            if q_min_n is None or barred_n is None:
                continue

            neigh_pci = neigh_cache.get("pci")
            q_offset = pci_offset_map.get(neigh_pci, 0.0) if neigh_pci is not None else 0.0

            n_suitable, s_rxlev_n, _ = check_s_criterion(
                rsrp_meas_dbm=rsrp_n,
                q_rxlevmin_field=q_min_n,
                cell_barred=barred_n,
                rsrq_meas_db=meas_rsrq.get(neigh_id),
                q_qualmin_db=neigh_cache.get("q_qualmin_db"),
            )

            rs, rn, is_better = calculate_r_criterion(rsrp_s, q_hyst, rsrp_n, q_offset)

            # Emit TraceEvent (kind='calc') per PLAN §5
            if self.trace_callback:
                calc_details = {
                    "ue_id": self.ue_id,
                    "serving_cell": serving_cell_id,
                    "target_cell": neigh_id,
                    "Rs": round(rs, 2),
                    "Rn": round(rn, 2),
                    "Qmeas_s": round(rsrp_s, 2),
                    "Qmeas_n": round(rsrp_n, 2),
                    "Qhyst": round(q_hyst, 2),
                    "Qoffset": round(q_offset, 2),
                    "Qoffsettemp": 0.0,
                    "neighbor_suitable": n_suitable,
                    "Srxlev_n": round(s_rxlev_n, 2),
                    "timer_start_ms": self.active_timer_start_ms,
                    "Treselection_s": t_reselection_s,
                    "time_camped_ms": (now_ms - camped_start_time_ms) if camped_start_time_ms is not None else 0,
                    "ts_sim_ms": now_ms,
                }
                trace_ev = make_trace_event(
                    run_id=self.run_id,
                    ts_sim_ms=now_ms,
                    src=self.ue_id,
                    dst=neigh_id,
                    kind="calc",
                    name="R-Criterion Evaluation",
                    proto="nr-rrc",
                    iface="Uu",
                    ue=self.ue_id,
                    calc=calc_details,
                )
                try:
                    self.trace_callback(trace_ev)
                except Exception as e:
                    logger.error(f"Error emitting R-criterion calc event: {e}")

            if not n_suitable:
                logger.debug(f"UE {self.ue_id}: Neighbor {neigh_id} fails S-criterion (Srxlev={s_rxlev_n:.2f}); excluded from ranking")
                continue

            if is_better and rn > best_rn:
                best_target = neigh_id
                best_rn = rn
                best_rs = rs

        # 6. Timer and trigger management
        if best_target is None:
            # Rn > Rs is not satisfied by any suitable neighbor
            if self.active_timer_target is not None:
                logger.info(f"UE {self.ue_id}: Condition Rn > Rs lost; cancelling timer for {self.active_timer_target}")
                self.cancel_timer()
            return None

        # Condition Rn > Rs holds for best_target
        treselection_ms = int(t_reselection_s * 1000)

        if self.active_timer_target != best_target:
            self.cancel_timer()
            self.active_timer_target = best_target
            self.active_timer_start_ms = now_ms
            self.active_timer_expiry_ms = now_ms + treselection_ms
            logger.info(
                f"UE {self.ue_id}: Started Treselection timer for {best_target}: "
                f"start={now_ms} ms, expiry={self.active_timer_expiry_ms} ms (Rs={best_rs:.2f}, Rn={best_rn:.2f})"
            )
            self._timer_handle = self.clock.call_at(
                self.active_timer_expiry_ms,
                self._on_timer_callback,
                best_target,
                serving_cell_id,
                cell_cache,
                camped_start_time_ms,
            )

        # Check if Treselection elapsed AND UE has camped on serving cell for > 1.0 s
        time_camped_ms = (now_ms - camped_start_time_ms) if camped_start_time_ms is not None else 0
        if now_ms >= (self.active_timer_expiry_ms or 0):
            if time_camped_ms > 1000:
                return self._execute_reselection(best_target, cell_cache, now_ms, best_rs, best_rn)
            else:
                logger.info(
                    f"UE {self.ue_id}: Treselection timer elapsed, but UE camped for only "
                    f"{time_camped_ms} ms (<= 1000 ms); reselection blocked per TS 38.304 §5.2.4.6."
                )

        return None

    def _on_timer_callback(
        self,
        target_cell: str,
        serving_cell_id: str,
        cell_cache: Dict[str, Dict[str, Any]],
        camped_start_time_ms: Optional[int],
    ) -> None:
        """Called by LocalClock when Treselection timer expires."""
        now_ms = self.clock.now_ms()
        if self.active_timer_target != target_cell:
            return

        time_camped_ms = (now_ms - camped_start_time_ms) if camped_start_time_ms is not None else 0
        if time_camped_ms <= 1000:
            logger.info(
                f"UE {self.ue_id}: Timer callback: UE camped for only {time_camped_ms} ms (<= 1000 ms); "
                f"reselection blocked per TS 38.304 §5.2.4.6."
            )
            return

        try:
            m_res = measure(self.ue_id, self.get_position(), cfg=self.radio_config_path)
            meas_rsrp = {}
            meas_rsrq = {}
            for cid, cval in m_res.items():
                if isinstance(cval, dict):
                    meas_rsrp[cid] = float(cval.get("rsrp", -140.0))
                    meas_rsrq[cid] = float(cval["rsrq"]) if "rsrq" in cval else None
                else:
                    meas_rsrp[cid] = float(cval)
                    meas_rsrq[cid] = None
        except Exception as e:
            logger.warning(f"UE {self.ue_id}: Timer expiry re-measure failed: {e}")
            self.cancel_timer()
            return

        if serving_cell_id not in meas_rsrp or target_cell not in meas_rsrp:
            self.cancel_timer()
            return

        serving_cache = cell_cache.get(serving_cell_id, {})
        target_cache = cell_cache.get(target_cell, {})
        q_hyst = parse_q_hyst(serving_cache.get("q_hyst", "dB2"))

        q_min_n = target_cache.get("q_rxlevmin_field")
        barred_n = target_cache.get("cell_barred")
        if q_min_n is None or barred_n is None:
            self.cancel_timer()
            return

        n_suitable, _, _ = check_s_criterion(
            rsrp_meas_dbm=meas_rsrp[target_cell],
            q_rxlevmin_field=q_min_n,
            cell_barred=barred_n,
            rsrq_meas_db=meas_rsrq.get(target_cell),
            q_qualmin_db=target_cache.get("q_qualmin_db"),
        )
        if not n_suitable:
            self.cancel_timer()
            return

        neigh_list = serving_cache.get("intra_freq_neigh_cell_list", [])
        q_offset = 0.0
        target_pci = target_cache.get("pci")
        for entry in neigh_list:
            if target_pci is not None and entry.get("physCellId") == target_pci:
                q_offset = parse_q_offset(entry.get("q-OffsetCell", "dB0"))
                break

        rs, rn, is_better = calculate_r_criterion(
            meas_rsrp[serving_cell_id], q_hyst, meas_rsrp[target_cell], q_offset
        )
        if not is_better:
            logger.info(f"UE {self.ue_id}: Condition Rn > Rs lost at timer expiry for {target_cell}; cancelling timer")
            self.cancel_timer()
            return

        self._execute_reselection(target_cell, cell_cache, now_ms, rs, rn)

    def _execute_reselection(
        self,
        target_cell: str,
        cell_cache: Dict[str, Dict[str, Any]],
        now_ms: int,
        rs: float = 0.0,
        rn: float = 0.0,
    ) -> str:
        """Trigger reselection callback and cancel active timer."""
        target_cache = cell_cache.get(target_cell, {})
        new_pci = target_cache.get("pci", 2)
        self.cancel_timer()
        if self.on_reselect:
            self.on_reselect(target_cell, new_pci)
        return target_cell
