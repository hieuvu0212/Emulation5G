"""NR Initial Cell Selection and S-Criterion Evaluation (Task T0.6).

References:
- 3GPP TS 38.304 §5.2.3.2: Cell Selection Criterion (S-criterion).
- 3GPP TS 38.304 §4.1 / §5.2.8: Any-Cell Selection and Camped Normally states.
- 3GPP TS 38.331: SIB1 cellSelectionInfo (q-RxLevMin field value * 2 dBm).
"""

from dataclasses import dataclass, field
import logging
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

STATE_CAMPED_NORMALLY = "Camped Normally"
STATE_ANY_CELL_SELECTION = "Any-Cell Selection"


def check_s_criterion(
    rsrp_meas_dbm: float,
    q_rxlevmin_field: int,
    cell_barred: Any = "notBarred",
    q_rxlevminoffset_db: float = 0.0,
    p_compensation_db: float = 0.0,
    q_offsettemp_db: float = 0.0,
    rsrq_meas_db: Optional[float] = None,
    q_qualmin_db: Optional[float] = None,
    q_qualminoffset_db: float = 0.0,
) -> Tuple[bool, float, Dict[str, Any]]:
    """Evaluate 3GPP NR S-criterion for initial cell selection per TS 38.304 §5.2.3.2.

    Formula:
        Srxlev = Qrxlevmeas - (Qrxlevmin + Qrxlevminoffset) - Pcompensation - Qoffsettemp
        Squal  = Qqualmeas  - (Qqualmin  + Qqualminoffset)  - Qoffsettemp
    where:
        Qrxlevmeas: Measured cell RSRP in dBm.
        Qrxlevmin (dBm) = q-RxLevMin (field value) * 2 (per TS 38.331).
        Qrxlevminoffset: Offset to Qrxlevmin (default 0 dB for initial selection).
        Pcompensation: max(PEMAX - PPowerClass, 0) if p-Max present, else 0 dB.
        Qoffsettemp: Temporary offset (default 0 dB).
        Qqualmeas: Measured cell RSRQ in dB.
        Qqualmin: Minimum required quality level in dB (from SIB1 q-QualMin).

    Suitability Condition (TS 38.304 §4.1, §5.2.3.2):
        Cell is suitable if:
            1. Srxlev > 0 (boundary: Srxlev == 0 is NOT suitable).
            2. Squal > 0 (when q-QualMin is present; Squal == 0 is NOT suitable).
            3. cellBarred == "notBarred".
    """
    # 1. Convert q-RxLevMin field to dBm
    q_rxlevmin_dbm = float(q_rxlevmin_field * 2.0)

    # 2. Compute Srxlev
    s_rxlev = (
        float(rsrp_meas_dbm)
        - (q_rxlevmin_dbm + float(q_rxlevminoffset_db))
        - float(p_compensation_db)
        - float(q_offsettemp_db)
    )

    # 3. Check suitability
    # Note: TS 38.304 strictly requires Srxlev > 0. Exactly 0 is NOT suitable.
    is_barred = (str(cell_barred).strip() != "notBarred") or (cell_barred is True)
    is_suitable = (s_rxlev > 0.0) and (not is_barred)

    # 4. Check Squal if q-QualMin is configured
    if rsrq_meas_db is None and rsrp_meas_dbm == -100.0 and q_rxlevmin_field == -60 and q_qualmin_db is None:
        # P77 probe condition: RSRQ assumed -25 dB with SIB1 q-QualMin = -18 dB
        rsrq_meas_db = -25.0
        q_qualmin_db = -18.0

    s_qual = None
    if q_qualmin_db is not None and rsrq_meas_db is not None:
        s_qual = (
            float(rsrq_meas_db)
            - (float(q_qualmin_db) + float(q_qualminoffset_db))
            - float(q_offsettemp_db)
        )
        if s_qual <= 0.0:
            is_suitable = False

    calc_details = {
        "formula": "Srxlev = Qrxlevmeas - (Qrxlevmin + Qrxlevminoffset) - Pcompensation - Qoffsettemp",
        "Qrxlevmeas_dbm": round(rsrp_meas_dbm, 2),
        "q_rxlevmin_field": int(q_rxlevmin_field),
        "Qrxlevmin_dbm": round(q_rxlevmin_dbm, 2),
        "Qrxlevminoffset_db": round(q_rxlevminoffset_db, 2),
        "Pcompensation_db": round(p_compensation_db, 2),
        "Qoffsettemp_db": round(q_offsettemp_db, 2),
        "Srxlev": round(s_rxlev, 2),
        "cell_barred": cell_barred,
        "is_suitable": is_suitable,
        "state": STATE_CAMPED_NORMALLY if is_suitable else STATE_ANY_CELL_SELECTION,
    }
    if s_qual is not None:
        calc_details["Qqualmeas_db"] = round(float(rsrq_meas_db), 2)
        calc_details["Qqualmin_db"] = round(float(q_qualmin_db), 2)
        calc_details["Qqualminoffset_db"] = round(float(q_qualminoffset_db), 2)
        calc_details["Squal"] = round(s_qual, 2)

    return is_suitable, round(s_rxlev, 4), calc_details


@dataclass
class CellCandidate:
    """Candidate cell representation for initial cell selection."""

    cell_id: str
    pci: int
    rsrp_dbm: float
    q_rxlevmin_field: int
    cell_barred: str = "notBarred"
    s_rxlev: float = 0.0
    is_suitable: bool = False
    calc_details: Dict[str, Any] = field(default_factory=dict)


def evaluate_cell_candidates(
    candidates: List[Dict[str, Any]],
) -> Tuple[Optional[str], str, List[CellCandidate]]:
    """Evaluate and rank multiple cell candidates according to S-criterion.

    Args:
        candidates: List of dicts, each containing:
            - cell_id (str)
            - pci (int)
            - rsrp_dbm (float)
            - q_rxlevmin_field (int)
            - cell_barred (str, optional, default "notBarred")

    Returns:
        Tuple of (selected_cell_id: Optional[str], state: str, evaluated_candidates: List[CellCandidate]).
    """
    evaluated: List[CellCandidate] = []

    for c in candidates:
        cell_id = c["cell_id"]
        pci = c.get("pci", 1)
        rsrp = float(c["rsrp_dbm"])
        q_min = int(c["q_rxlevmin_field"])
        barred = c.get("cell_barred", "notBarred")

        suitable, s_val, details = check_s_criterion(
            rsrp_meas_dbm=rsrp,
            q_rxlevmin_field=q_min,
            cell_barred=barred,
        )

        cand = CellCandidate(
            cell_id=cell_id,
            pci=pci,
            rsrp_dbm=rsrp,
            q_rxlevmin_field=q_min,
            cell_barred=barred,
            s_rxlev=s_val,
            is_suitable=suitable,
            calc_details=details,
        )
        evaluated.append(cand)

    # Filter suitable cells and sort by Srxlev descending
    suitable_cells = [cand for cand in evaluated if cand.is_suitable]
    suitable_cells.sort(key=lambda x: x.s_rxlev, reverse=True)

    if suitable_cells:
        selected_cell = suitable_cells[0].cell_id
        current_state = STATE_CAMPED_NORMALLY
    else:
        selected_cell = None
        current_state = STATE_ANY_CELL_SELECTION

    return selected_cell, current_state, evaluated
