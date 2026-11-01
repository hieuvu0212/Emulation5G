"""Emu5G Radio Channel Model.

Implements 3GPP TR 38.901 Urban Macro (UMa) pathloss and RSRP calculation
for Band n41 (fc = 2.55 GHz).
"""

import math
from typing import Tuple

# Default constants matching 3GPP TR 38.901 and PLAN §4
FC_GHZ_N41 = 2.55
H_BS_M = 25.0
H_UT_M = 1.5
C_LIGHT = 3.0e8
P_TX_DBM_DEFAULT = 46.0  # 40 W
N_PRB_DEFAULT = 273      # 100 MHz, SCS 30 kHz
N_RE_PER_PRB = 12
N_RE_TOTAL_DEFAULT = N_PRB_DEFAULT * N_RE_PER_PRB  # 3276 REs
SENSITIVITY_THRESHOLD_DEFAULT = -140.0             # dBm


def compute_breakpoint_distance(
    fc_ghz: float = FC_GHZ_N41,
    h_bs: float = H_BS_M,
    h_ut: float = H_UT_M,
) -> float:
    """Calculate break-point distance d'BP in meters according to 3GPP TR 38.901 Table 7.4.1-1.

    Formula:
        d'BP = 4 * (h_BS - 1.0) * (h_UT - 1.0) * (fc * 1e9) / c
    """
    return 4.0 * (h_bs - 1.0) * (h_ut - 1.0) * (fc_ghz * 1e9) / C_LIGHT


def compute_pathloss_uma(
    d2d_m: float,
    fc_ghz: float = FC_GHZ_N41,
    h_bs: float = H_BS_M,
    h_ut: float = H_UT_M,
) -> Tuple[float, float, float]:
    """Calculate 3D distance, LOS pathloss, and NLOS pathloss in dB.

    Follows 3GPP TR 38.901 Table 7.4.1-1 (UMa model, 10 m <= d2D <= 5000 m).

    Returns:
        (d3d_m, pl_los_db, pl_nlos_db)
    """
    delta_h = h_bs - h_ut
    d3d_m = math.hypot(d2d_m, delta_h)
    d_bp_prime = compute_breakpoint_distance(fc_ghz=fc_ghz, h_bs=h_bs, h_ut=h_ut)

    # LOS Pathloss
    if d2d_m <= d_bp_prime:
        pl_los = 28.0 + 22.0 * math.log10(d3d_m) + 20.0 * math.log10(fc_ghz)
    else:
        pl_los = (
            28.0
            + 40.0 * math.log10(d3d_m)
            + 20.0 * math.log10(fc_ghz)
            - 9.0 * math.log10(d_bp_prime**2 + delta_h**2)
        )

    # NLOS' Pathloss: 13.54 + 39.08 * log10(d3D) + 20 * log10(fc) - 0.6 * (h_UT - 1.5)
    pl_nlos_prime = (
        13.54
        + 39.08 * math.log10(d3d_m)
        + 20.0 * math.log10(fc_ghz)
        - 0.6 * (h_ut - 1.5)
    )
    pl_nlos = max(pl_los, pl_nlos_prime)

    return d3d_m, pl_los, pl_nlos


def compute_tx_power_per_re(
    p_tx_dbm: float = P_TX_DBM_DEFAULT,
    n_re: int = N_RE_TOTAL_DEFAULT,
) -> float:
    """Calculate transmit power per Resource Element (P_tx_RE) in dBm.

    P_tx_RE = P_tx - 10 * log10(n_re)
    """
    return p_tx_dbm - 10.0 * math.log10(n_re)


def compute_rsrp(
    d2d_m: float,
    p_tx_dbm: float = P_TX_DBM_DEFAULT,
    n_re: int = N_RE_TOTAL_DEFAULT,
    fc_ghz: float = FC_GHZ_N41,
    h_bs: float = H_BS_M,
    h_ut: float = H_UT_M,
) -> float:
    """Calculate Reference Signal Received Power (RSRP) in dBm.

    RSRP = P_tx_RE - PL_NLOS
    """
    p_tx_re = compute_tx_power_per_re(p_tx_dbm=p_tx_dbm, n_re=n_re)
    _, _, pl_nlos = compute_pathloss_uma(d2d_m=d2d_m, fc_ghz=fc_ghz, h_bs=h_bs, h_ut=h_ut)
    return p_tx_re - pl_nlos


def is_signal_detectable(
    rsrp_dbm: float,
    sensitivity_threshold_dbm: float = SENSITIVITY_THRESHOLD_DEFAULT,
) -> bool:
    """Check if received signal power exceeds physical sensitivity threshold.

    Strict rule (PLAN §1.3): Only physical threshold filtering is done;
    cell selection criteria (S_rxlev) is evaluated exclusively by UE.
    """
    return rsrp_dbm >= sensitivity_threshold_dbm
