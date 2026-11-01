"""Emu5G Radio Channel Model.

Implements 3GPP TR 38.901 Urban Macro (UMa) pathloss and RSRP calculation
for Band n41 (fc = 2.55 GHz) and multi-cell measurements (RSRP, SINR, RSRQ).
"""

import math
import os
from pathlib import Path
import random
from typing import Any, Dict, List, Optional, Tuple, Union
import yaml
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
    if not (math.isfinite(fc_ghz) and math.isfinite(h_bs) and math.isfinite(h_ut)):
        raise ValueError("Frequency and antenna heights must be finite real numbers")
    if fc_ghz <= 0 or h_bs <= 1.0 or h_ut <= 1.0:
        raise ValueError("Invalid physical dimensions for breakpoint distance calculation")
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
    if not (math.isfinite(d2d_m) and math.isfinite(fc_ghz) and math.isfinite(h_bs) and math.isfinite(h_ut)):
        raise ValueError("Distance, frequency, and heights must be finite real numbers")
    if d2d_m < 0:
        raise ValueError(f"Distance d2d_m cannot be negative: {d2d_m}")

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
    if not math.isfinite(p_tx_dbm):
        raise ValueError("Transmit power must be a finite real number")
    if n_re <= 0:
        raise ValueError(f"Resource elements count must be positive: {n_re}")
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
    if not math.isfinite(d2d_m):
        raise ValueError(f"Distance must be a finite real number, got {d2d_m}")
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
    if not (math.isfinite(rsrp_dbm) and math.isfinite(sensitivity_threshold_dbm)):
        raise ValueError("RSRP and sensitivity threshold must be finite real numbers")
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
    if not (math.isfinite(scs_khz) and math.isfinite(noise_figure_db)):
        raise ValueError("SCS and noise figure must be finite real numbers")
    if scs_khz <= 0:
        raise ValueError("SCS must be positive")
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
    if not (math.isfinite(sigma_los_db) and math.isfinite(sigma_nlos_db)):
        raise ValueError("Shadowing standard deviations must be finite real numbers")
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
    if not (math.isfinite(fc1_ghz) and math.isfinite(fc2_ghz) and math.isfinite(threshold_mhz)):
        raise ValueError("Frequencies and threshold must be finite real numbers")
    return abs(fc1_ghz - fc2_ghz) * 1000.0 < threshold_mhz


def compute_sinr(
    rsrp_serving_dbm: float,
    rsrp_interferers_dbm: List[float],
    n0_dbm: float,
    load: float = 1.0,
) -> float:
    """Calculate Signal to Interference plus Noise Ratio (SINR) in dB.

    Calculated in linear power (mW) domain:
        S = 10^(RSRP_serving / 10)
        I = sum( 10^(RSRP_interferer_i / 10) ) * load
        N0 = 10^(N0_dbm / 10)
        SINR_linear = S / (I + N0)
        SINR_dB = 10 * log10(SINR_linear)
    """
    if not (math.isfinite(rsrp_serving_dbm) and math.isfinite(n0_dbm) and math.isfinite(load)):
        raise ValueError("RSRP, noise, and load must be finite real numbers")
    for p in rsrp_interferers_dbm:
        if not math.isfinite(p):
            raise ValueError(f"Interferer RSRP must be finite: {p}")
    s_mw = 10.0 ** (rsrp_serving_dbm / 10.0)
    i_mw = sum(10.0 ** (p / 10.0) for p in rsrp_interferers_dbm) * load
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
        RSSI = 12 * N * (S + sum(I) * load + N0)
        RSRQ_linear = S / (12 * (S + sum(I) * load + N0))
        RSRQ_dB = RSRP - 10*log10(12) - 10*log10(S_mW + I_mW * load + N0_mW)

    Note: When there is zero interference and negligible noise (S >> I + N0),
    RSRQ approaches -10 * log10(12) = -10.79 dB.

    If clamp is True, clamps result to 3GPP TS 38.133 Table 10.1.11.1-1
    reporting range [-43.0, 20.0] dB.
    """
    if not (math.isfinite(rsrp_dbm) and math.isfinite(n0_dbm) and math.isfinite(load)):
        raise ValueError("RSRP, noise, and load must be finite real numbers")
    for p in rsrp_interferers_dbm:
        if not math.isfinite(p):
            raise ValueError(f"Interferer RSRP must be finite: {p}")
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


def _resolve_cfg(cfg: Optional[Union[Dict[str, Any], str, Path]] = None) -> Dict[str, Any]:
    """Helper to resolve and load configuration dictionary."""
    if isinstance(cfg, dict):
        return cfg
    from emu5g.radio.air import resolve_config_path
    path_arg = str(cfg) if cfg is not None else None
    path = resolve_config_path(path_arg)
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return yaml.safe_load(f) or {}
    return {}


def measure(
    ue_id: str,
    ue_pos: Tuple[float, float],
    cells: Optional[Dict[str, Any]] = None,
    cfg: Optional[Union[Dict[str, Any], str, Path]] = None,
) -> Dict[str, Dict[str, float]]:
    """Measure RSRP, SINR, and RSRQ for all cells from a UE position.

    Loads noise_figure_db, load, and shadowing settings from configuration.
    Identifies co-channel interferers per cell.
    Returns:
        dict[cell_id, {"rsrp": float, "sinr": float, "rsrq": float}]
    """
    if not (math.isfinite(ue_pos[0]) and math.isfinite(ue_pos[1])):
        raise ValueError(f"UE position coordinates must be finite: {ue_pos}")

    cfg_dict = _resolve_cfg(cfg)
    channel_cfg = cfg_dict.get("channel", {})
    noise_figure_db = float(channel_cfg.get("noise_figure_db", 7.0))
    load = float(channel_cfg.get("load", 1.0))
    shadowing_cfg = channel_cfg.get("shadowing", {})
    shadowing_enabled = bool(shadowing_cfg.get("enabled", False))
    sigma_los_db = float(shadowing_cfg.get("sigma_los_db", 4.0))
    sigma_nlos_db = float(shadowing_cfg.get("sigma_nlos_db", 6.0))
    seed = int(shadowing_cfg.get("seed", 20261031))

    if cells is None:
        cells = cfg_dict.get("cells", {})

    # First pass: compute RSRP for every cell at ue_pos
    cell_rsrp: Dict[str, float] = {}
    cell_meta: Dict[str, Dict[str, Any]] = {}

    for c_id, c_data in cells.items():
        pos = c_data.get("position", [0.0, 0.0])
        if not (math.isfinite(pos[0]) and math.isfinite(pos[1])):
            raise ValueError(f"Cell {c_id} position coordinates must be finite: {pos}")
        d2d = math.hypot(pos[0] - ue_pos[0], pos[1] - ue_pos[1])
        if not math.isfinite(d2d):
            raise ValueError(f"Distance between UE and cell {c_id} must be finite: {d2d}")

        fc = float(c_data.get("fc_ghz", FC_GHZ_N41))
        p_tx = float(c_data.get("p_tx_dbm", P_TX_DBM_DEFAULT))
        prb = int(c_data.get("prb", N_PRB_DEFAULT))
        n_re = int(c_data.get("n_re", prb * N_RE_PER_PRB))
        scs = float(c_data.get("scs_khz", 30.0))

        rsrp = compute_rsrp(d2d_m=d2d, p_tx_dbm=p_tx, n_re=n_re, fc_ghz=fc)
        if shadowing_enabled:
            rsrp += compute_shadowing(
                ue_id=ue_id,
                cell_id=c_id,
                base_seed=seed,
                los=False,
                sigma_los_db=sigma_los_db,
                sigma_nlos_db=sigma_nlos_db,
            )
        cell_rsrp[c_id] = rsrp
        cell_meta[c_id] = {"fc_ghz": fc, "scs_khz": scs}

    # Second pass: compute SINR and RSRQ with co-channel interference and load
    results: Dict[str, Dict[str, float]] = {}
    for c_id, rsrp in cell_rsrp.items():
        fc = cell_meta[c_id]["fc_ghz"]
        scs = cell_meta[c_id]["scs_khz"]
        n0_dbm = compute_noise_power_re(scs_khz=scs, noise_figure_db=noise_figure_db)

        # Collect co-channel interferers
        interferers: List[float] = []
        for other_id, other_rsrp in cell_rsrp.items():
            if other_id == c_id:
                continue
            if is_co_channel(fc, cell_meta[other_id]["fc_ghz"]):
                interferers.append(other_rsrp)

        sinr = compute_sinr(
            rsrp_serving_dbm=rsrp,
            rsrp_interferers_dbm=interferers,
            n0_dbm=n0_dbm,
            load=load,
        )

        rsrq = compute_rsrq(
            rsrp_dbm=rsrp,
            rsrp_interferers_dbm=interferers,
            n0_dbm=n0_dbm,
            load=load,
            clamp=True,
        )

        results[c_id] = {
            "rsrp": rsrp,
            "sinr": sinr,
            "rsrq": rsrq,
        }

    return results
