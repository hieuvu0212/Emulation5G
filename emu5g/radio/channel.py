"""Emu5G Radio Channel Model.

Implements 3GPP TR 38.901 Urban Macro (UMa) pathloss and RSRP calculation
for Band n41 (fc = 2.55 GHz).
"""

import math
import random
from typing import List, Optional, Tuple
import zlib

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


def compute_noise_power_re(
    scs_khz: float = 30.0,
    noise_figure_db: float = 7.0,
) -> float:
    """Calculate thermal noise power per Resource Element (N0_RE) in dBm.

    Formula:
        N0_RE = -174.0 + 10 * log10(SCS_Hz) + NF
    For 30 kHz (NR): -174 + 44.77 + 7 = -122.23 dBm.
    For 15 kHz (LTE): -174 + 41.76 + 7 = -125.24 dBm.
    """
    scs_hz = scs_khz * 1000.0
    return -174.0 + 10.0 * math.log10(scs_hz) + noise_figure_db


def compute_shadowing(
    ue_id: str,
    cell_id: str,
    base_seed: int = 20261031,
    los: bool = False,
    sigma_los_db: float = 4.0,
    sigma_nlos_db: float = 6.0,
) -> float:
    """Generate deterministic log-normal shadowing loss in dB.

    Uses independent pseudo-random seed per UE-cell pair:
        seed = base_seed ^ (crc32(ue_id + "|" + cell_id) & 0xFFFFFFFF)
    Distribution: Gaussian with zero mean and standard deviation sigma.
    """
    sigma = sigma_los_db if los else sigma_nlos_db
    key_bytes = f"{ue_id}|{cell_id}".encode("utf-8")
    pair_seed = (base_seed ^ (zlib.crc32(key_bytes) & 0xFFFFFFFF)) & 0xFFFFFFFF
    rng = random.Random(pair_seed)
    return rng.gauss(0.0, sigma)


def is_co_channel(
    fc1_ghz: float,
    fc2_ghz: float,
    threshold_mhz: float = 10.0,
) -> bool:
    """Check if two carrier frequencies fall into the same channel / band.

    Cells on different frequencies (e.g. 1.835 GHz LTE vs 2.55 GHz NR) do not interfere.
    """
    return abs(fc1_ghz - fc2_ghz) * 1000.0 < threshold_mhz


def compute_sinr(
    rsrp_serving_dbm: float,
    rsrp_interferers_dbm: List[float],
    n0_dbm: float,
) -> float:
    """Calculate Signal to Interference plus Noise Ratio (SINR) in dB.

    Calculated in linear power (mW) domain:
        S = 10^(RSRP_serving / 10)
        I = sum( 10^(RSRP_interferer_i / 10) )
        N0 = 10^(N0_dbm / 10)
        SINR_linear = S / (I + N0)
        SINR_dB = 10 * log10(SINR_linear)
    """
    s_mw = 10.0 ** (rsrp_serving_dbm / 10.0)
    i_mw = sum(10.0 ** (p / 10.0) for p in rsrp_interferers_dbm)
    n0_mw = 10.0 ** (n0_dbm / 10.0)
    sinr_linear = s_mw / (i_mw + n0_mw)
    return 10.0 * math.log10(sinr_linear)


def compute_rsrq(
    rsrp_dbm: float,
    rsrp_interferers_dbm: List[float],
    n0_dbm: float,
    load: float = 1.0,
    clamp: bool = False,
) -> float:
    """Calculate Reference Signal Received Quality (RSRQ) in dB.

    Follows 3GPP TS 38.215 §5.1.3:
        RSRQ = N * RSRP / RSSI
    Under full load assumption (load = 1.0):
        RSSI across N PRBs (each with 12 REs) is:
        RSSI = 12 * N * (S + sum(I) + N0)
        RSRQ_linear = S / (12 * (S + sum(I) + N0))
        RSRQ_dB = RSRP - 10*log10(12) - 10*log10(S_mW + I_mW + N0_mW)

    Note: When there is zero interference and negligible noise (S >> I + N0),
    RSRQ approaches -10 * log10(12) = -10.79 dB.

    If clamp is True, clamps result to 3GPP TS 38.133 valid reporting range [-43.0, 20.0] dB.
    """
    s_mw = 10.0 ** (rsrp_dbm / 10.0)
    i_mw = sum(10.0 ** (p / 10.0) for p in rsrp_interferers_dbm)
    n0_mw = 10.0 ** (n0_dbm / 10.0)

    # RSSI per RE across bandwidth under load factor
    # When load = 1.0, all REs are loaded with data/signal + noise
    rssi_per_re_mw = s_mw + i_mw * load + n0_mw
    rsrq_linear = s_mw / (12.0 * rssi_per_re_mw)
    rsrq_db = 10.0 * math.log10(rsrq_linear)

    if clamp:
        return max(-43.0, min(20.0, rsrq_db))
    return rsrq_db

