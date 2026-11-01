"""Unit and Conformance Tests for Task T0.5: Radio Channel Model (N0, SINR, RSRQ, Shadowing, Measure).

References:
- 3GPP TR 38.901 Table 7.4.1-1: UMa Pathloss Model.
- 3GPP TS 38.215 §5.1.3: Reference Signal Received Quality (RSRQ).
- 3GPP TS 38.133 Table 10.1.11.1-1: RSRQ reporting range [-43.0, 20.0] dB.
- Review 13 §5.2 Benchmark Table.
- Review 14 §5.4: measure() function, input validation, and mutations M1..M7.
"""

import math
import statistics
import pytest

from emu5g.radio.channel import (
    FC_GHZ_N41,
    compute_noise_power_re,
    compute_pathloss_uma,
    compute_rsrp,
    compute_rsrq,
    compute_shadowing,
    compute_sinr,
    is_co_channel,
    measure,
)


def test_thermal_noise_power_re_nr_and_lte():
    """Verify thermal noise power per RE for NR (30 kHz) and LTE (15 kHz) with NF = 7 dB."""
    # 30 kHz SCS: -174 + 10*log10(30000) + 7 = -122.2288 dBm
    n0_30khz = compute_noise_power_re(scs_khz=30.0, noise_figure_db=7.0)
    assert abs(n0_30khz - (-122.23)) < 0.01, f"Expected -122.23 dBm for 30 kHz SCS, got {n0_30khz:.2f}"

    # 15 kHz SCS: -174 + 10*log10(15000) + 7 = -125.2391 dBm
    n0_15khz = compute_noise_power_re(scs_khz=15.0, noise_figure_db=7.0)
    assert abs(n0_15khz - (-125.24)) < 0.01, f"Expected -125.24 dBm for 15 kHz SCS, got {n0_15khz:.2f}"


def test_review13_table_5_2_benchmark_values():
    """Verify Table 5.2 reference values across x=50m, 600m, 1000m within ±0.05 dB tolerance.

    Setup:
        gnb1 at (0, 0), gnb2 at (1200, 0) on Band n41 (2.55 GHz, 273 PRBs, 46 dBm).
        UE along x-axis, NLOS, no shadowing, NF = 7 dB, full load (load = 1.0).
    """
    n0_re_dbm = compute_noise_power_re(scs_khz=30.0, noise_figure_db=7.0)

    # Table 5.2 benchmark rows: (x, expected_rsrp1, expected_rsrp2, expected_sinr, expected_rsrq)
    benchmarks = [
        (50.0, -78.91, -130.44, 42.70, -10.79),
        (600.0, -119.41, -119.41, -1.82, -14.81),
        (1000.0, -128.07, -100.86, -27.24, -38.04),
    ]

    for x, exp_rsrp1, exp_rsrp2, exp_sinr, exp_rsrq in benchmarks:
        d1 = x
        d2 = abs(1200.0 - x)

        rsrp1 = compute_rsrp(d1)
        rsrp2 = compute_rsrp(d2)

        sinr = compute_sinr(rsrp_serving_dbm=rsrp1, rsrp_interferers_dbm=[rsrp2], n0_dbm=n0_re_dbm)
        rsrq = compute_rsrq(rsrp_dbm=rsrp1, rsrp_interferers_dbm=[rsrp2], n0_dbm=n0_re_dbm, load=1.0)

        assert abs(rsrp1 - exp_rsrp1) <= 0.05, f"At x={x}m: RSRP1 {rsrp1:.2f} != {exp_rsrp1}"
        assert abs(rsrp2 - exp_rsrp2) <= 0.05, f"At x={x}m: RSRP2 {rsrp2:.2f} != {exp_rsrp2}"
        assert abs(sinr - exp_sinr) <= 0.05, f"At x={x}m: SINR {sinr:.2f} != {exp_sinr}"
        assert abs(rsrq - exp_rsrq) <= 0.05, f"At x={x}m: RSRQ {rsrq:.2f} != {exp_rsrq}"


def test_measure_with_config_table_5_2_benchmarks():
    """Verify measure() loads radio_config.yaml and replicates Table 5.2 at 50m, 600m, 1000m."""
    benchmarks = [
        (50.0, -78.91, -130.44, 42.70, -10.79),
        (600.0, -119.41, -119.41, -1.82, -14.81),
        (1000.0, -128.07, -100.86, -27.24, -38.04),
    ]

    for x, exp_rsrp1, exp_rsrp2, exp_sinr, exp_rsrq in benchmarks:
        meas = measure(ue_id="ue1", ue_pos=(x, 0.0), cfg="radio_config.yaml")

        assert "gnb1" in meas and "gnb2" in meas and "enb1" in meas

        g1 = meas["gnb1"]
        g2 = meas["gnb2"]

        assert abs(g1["rsrp"] - exp_rsrp1) <= 0.05, f"At x={x}m: gnb1 RSRP {g1['rsrp']:.2f} != {exp_rsrp1}"
        assert abs(g2["rsrp"] - exp_rsrp2) <= 0.05, f"At x={x}m: gnb2 RSRP {g2['rsrp']:.2f} != {exp_rsrp2}"
        assert abs(g1["sinr"] - exp_sinr) <= 0.05, f"At x={x}m: gnb1 SINR {g1['sinr']:.2f} != {exp_sinr}"
        assert abs(g1["rsrq"] - exp_rsrq) <= 0.05, f"At x={x}m: gnb1 RSRQ {g1['rsrq']:.2f} != {exp_rsrq}"


def test_measure_enb_isolation_and_scs():
    """Verify that eNB1 (1.835 GHz, SCS 15 kHz) does not interfere with gNB1/gNB2 on Band n41."""
    # At x=50m, measure all cells
    meas_all = measure(ue_id="ue1", ue_pos=(50.0, 0.0), cfg="radio_config.yaml")

    # Measure with only gNB cells (no eNB)
    cells_gnb_only = {
        "gnb1": {"fc_ghz": 2.55, "p_tx_dbm": 46.0, "prb": 273, "scs_khz": 30.0, "position": [0.0, 0.0]},
        "gnb2": {"fc_ghz": 2.55, "p_tx_dbm": 46.0, "prb": 273, "scs_khz": 30.0, "position": [1200.0, 0.0]},
    }
    meas_gnb_only = measure(ue_id="ue1", ue_pos=(50.0, 0.0), cells=cells_gnb_only, cfg="radio_config.yaml")

    # The presence of eNB1 must not change gnb1's SINR or RSRQ
    assert abs(meas_all["gnb1"]["sinr"] - meas_gnb_only["gnb1"]["sinr"]) < 1e-6
    assert abs(meas_all["gnb1"]["rsrq"] - meas_gnb_only["gnb1"]["rsrq"]) < 1e-6

    # eNB1 has no co-channel interferers, so its SINR is determined purely by N0 (15 kHz)
    # N0_15khz = -125.24 dBm. At 50m, RSRP ~ -71.84 dBm => SINR ~ 53.40 dB
    enb1 = meas_all["enb1"]
    expected_sinr_enb = enb1["rsrp"] - (-125.239)
    assert abs(enb1["sinr"] - expected_sinr_enb) < 0.05


def test_measure_shadowing_toggle():
    """Verify that enabling shadowing shifts RSRP by compute_shadowing."""
    cfg_no_sh = {
        "channel": {
            "noise_figure_db": 7.0,
            "load": 1.0,
            "shadowing": {"enabled": False, "sigma_los_db": 4.0, "sigma_nlos_db": 6.0, "seed": 20261031},
        },
        "cells": {
            "gnb1": {"fc_ghz": 2.55, "p_tx_dbm": 46.0, "prb": 273, "scs_khz": 30.0, "position": [0.0, 0.0]},
        },
    }
    cfg_sh = {
        "channel": {
            "noise_figure_db": 7.0,
            "load": 1.0,
            "shadowing": {"enabled": True, "sigma_los_db": 4.0, "sigma_nlos_db": 6.0, "seed": 20261031},
        },
        "cells": {
            "gnb1": {"fc_ghz": 2.55, "p_tx_dbm": 46.0, "prb": 273, "scs_khz": 30.0, "position": [0.0, 0.0]},
        },
    }

    res_no_sh = measure(ue_id="ue1", ue_pos=(100.0, 0.0), cfg=cfg_no_sh)
    res_sh = measure(ue_id="ue1", ue_pos=(100.0, 0.0), cfg=cfg_sh)

    expected_sh = compute_shadowing("ue1", "gnb1", base_seed=20261031, los=False, sigma_nlos_db=6.0)
    diff = res_sh["gnb1"]["rsrp"] - res_no_sh["gnb1"]["rsrp"]
    assert abs(diff - expected_sh) < 1e-9


def test_shadowing_reproducibility_and_isolation():
    """Verify shadowing repeatability with fixed seed, divergence with different seed, and pair isolation."""
    # Identical runs with same base_seed produce identical values
    val1 = compute_shadowing("ue1", "gnb1", base_seed=42, los=False, sigma_nlos_db=6.0)
    val2 = compute_shadowing("ue1", "gnb1", base_seed=42, los=False, sigma_nlos_db=6.0)
    assert val1 == val2, "Shadowing with identical seeds must be strictly deterministic"

    # Different seed produces different value
    val_diff_seed = compute_shadowing("ue1", "gnb1", base_seed=43, los=False, sigma_nlos_db=6.0)
    assert val1 != val_diff_seed, "Different seeds must produce different shadowing values"

    # Different cell_id produces different value
    val_cell2 = compute_shadowing("ue1", "gnb2", base_seed=42, los=False, sigma_nlos_db=6.0)
    assert val1 != val_cell2, "Different cells for same UE must receive independent shadowing"

    # Different ue_id produces different value
    val_ue2 = compute_shadowing("ue2", "gnb1", base_seed=42, los=False, sigma_nlos_db=6.0)
    assert val1 != val_ue2, "Different UEs for same cell must receive independent shadowing"


def test_shadowing_nlos_statistical_distribution_10000_samples():
    """Verify log-normal shadowing NLOS distribution over 10,000 samples has zero mean and std dev ~ sigma (within ±5%)."""
    sigma = 6.0
    samples = []
    base_seed = 12345
    for i in range(10000):
        s = compute_shadowing(f"ue_{i}", "gnb1", base_seed=base_seed, los=False, sigma_nlos_db=sigma)
        samples.append(s)

    mean_val = statistics.mean(samples)
    std_val = statistics.stdev(samples)

    assert abs(mean_val) < 0.15, f"Shadowing mean {mean_val:.4f} should be approximately 0.0"
    assert abs(std_val - sigma) / sigma < 0.05, f"Shadowing std {std_val:.4f} should be within 5% of sigma {sigma}"


def test_shadowing_los_statistical_distribution_10000_samples():
    """Verify log-normal shadowing in LOS uses sigma_los_db = 4.0 dB (TR 38.901 Table 7.4.1-1). Kills M4."""
    sigma_los = 4.0
    sigma_nlos = 6.0
    samples = []
    base_seed = 99999
    for i in range(10000):
        s = compute_shadowing(
            f"ue_{i}",
            "gnb1",
            base_seed=base_seed,
            los=True,
            sigma_los_db=sigma_los,
            sigma_nlos_db=sigma_nlos,
        )
        samples.append(s)

    mean_val = statistics.mean(samples)
    std_val = statistics.stdev(samples)

    assert abs(mean_val) < 0.15, f"LOS Shadowing mean {mean_val:.4f} should be approximately 0.0"
    # std_val must be within 5% of 4.0 dB (3.80 - 4.20 dB).
    # If M4 is active (using sigma_nlos = 6.0 dB), std_val will be ~6.0 dB, failing this assertion.
    assert abs(std_val - sigma_los) < 0.20, f"LOS Shadowing std {std_val:.4f} must be close to sigma_los {sigma_los}"
    assert std_val < 5.0, f"LOS Shadowing std {std_val:.4f} must not be equal to sigma_nlos (6.0 dB)"


def test_rsrq_clamping_bounds_and_valid_range():
    """Verify RSRQ clamping to 3GPP TS 38.133 Table 10.1.11.1-1 range [-43.0, 20.0] dB. Kills M6."""
    # 1. Extreme interference case: raw RSRQ << -50 dB
    # Under TS 38.133, reporting range lowest index is -43.0 dB.
    # If M6 is active, clamp is max(-34.0, ...), which erroneously returns -34.0 dB instead of -43.0 dB.
    clamped_low = compute_rsrq(
        rsrp_dbm=-150.0,
        rsrp_interferers_dbm=[-80.0],
        n0_dbm=-122.23,
        clamp=True,
    )
    assert clamped_low == -43.0, f"RSRQ lower clamp must be -43.0 dB (TS 38.133), got {clamped_low}"

    # 2. Case where raw RSRQ is -38.04 dB (e.g. at x=1000m):
    # Under correct code: -38.04 is within [-43.0, 20.0], so it returns -38.04 dB.
    # Under M6 (clamp lower bound -34.0 dB): max(-34.0, -38.04) returns -34.0 dB!
    val_38 = compute_rsrq(
        rsrp_dbm=-128.07,
        rsrp_interferers_dbm=[-100.86],
        n0_dbm=-122.23,
        clamp=True,
    )
    assert abs(val_38 - (-38.04)) < 0.05, f"RSRQ of -38.04 dB must not be clamped to -34.0 dB, got {val_38}"

    # 3. High RSRQ bound test
    clamped_high = compute_rsrq(
        rsrp_dbm=-40.0,
        rsrp_interferers_dbm=[],
        n0_dbm=-140.0,
        clamp=True,
    )
    assert -43.0 <= clamped_high <= 20.0


def test_frequency_isolation_between_enb_and_gnb():
    """Verify frequency isolation: eNB on 1.835 GHz does not interfere with gNB on 2.55 GHz."""
    fc_gnb = 2.55   # Band n41
    fc_enb = 1.835  # Band 3

    assert is_co_channel(fc_gnb, fc_gnb) is True
    assert is_co_channel(fc_gnb, fc_enb) is False

    # SINR when eNB is filtered out:
    n0_dbm = compute_noise_power_re(scs_khz=30.0, noise_figure_db=7.0)
    rsrp_serving = -78.91
    sinr_no_interf = compute_sinr(rsrp_serving, [], n0_dbm)
    assert abs(sinr_no_interf - (rsrp_serving - n0_dbm)) < 0.01
    assert sinr_no_interf > 40.0


def test_non_finite_inputs_raise_value_error():
    """Verify non-finite inputs (NaN, inf, -inf) raise ValueError across public functions."""
    # compute_rsrp with NaN/inf
    with pytest.raises(ValueError):
        compute_rsrp(float("nan"))
    with pytest.raises(ValueError):
        compute_rsrp(float("inf"))
    with pytest.raises(ValueError):
        compute_rsrp(-float("inf"))

    # compute_pathloss_uma with NaN/inf
    with pytest.raises(ValueError):
        compute_pathloss_uma(float("nan"))
    with pytest.raises(ValueError):
        compute_pathloss_uma(100.0, fc_ghz=float("nan"))

    # measure() with NaN/inf coordinates
    with pytest.raises(ValueError):
        measure("ue1", (float("nan"), 0.0))
    with pytest.raises(ValueError):
        measure("ue1", (0.0, float("inf")))


def test_t02b_rsrp_regression_preserved():
    """Regression check: RSRP calculation remains backwards compatible with Task T0.2b (P39)."""
    # eNB band 3 at d=500m
    d3d, _, pl_nlos = compute_pathloss_uma(d2d_m=500.0, fc_ghz=1.835)
    p_tx_re_enb = 46.0 - 10.0 * math.log10(100 * 12)  # 100 PRBs
    rsrp_enb_500m = p_tx_re_enb - pl_nlos
    assert abs(rsrp_enb_500m - (-109.10)) < 0.05, f"Expected -109.10 dBm for eNB at 500m, got {rsrp_enb_500m:.2f}"


def test_measure_reads_config_parameters_and_clamps_rsrq():
    """Verify that measure() dynamically reads noise_figure_db, load, and shadowing seed from cfg, and clamps RSRQ (Review 15 §5.3)."""
    import copy
    import yaml

    with open("radio_config.yaml", "r", encoding="utf-8") as f:
        base_cfg = yaml.safe_load(f)

    # 1. noise_figure_db: 7 -> 9 dB decreases enb1 SINR by exactly 2.00 dB (kills O14)
    m_base = measure("ue1", (600.0, 0.0), cfg=base_cfg)
    cfg_nf9 = copy.deepcopy(base_cfg)
    cfg_nf9["channel"]["noise_figure_db"] = 9.0
    m_nf9 = measure("ue1", (600.0, 0.0), cfg=cfg_nf9)
    delta_sinr_enb = m_base["enb1"]["sinr"] - m_nf9["enb1"]["sinr"]
    assert abs(delta_sinr_enb - 2.00) < 0.01, f"Expected exactly 2.00 dB decrease in enb1 SINR, got {delta_sinr_enb:.4f}"

    # 2. load: 1.0 -> 0.5 at x=600m matches hand-calculated S / (0.5*I + N0) (kills O13)
    cfg_load05 = copy.deepcopy(base_cfg)
    cfg_load05["channel"]["load"] = 0.5
    m_load05 = measure("ue1", (600.0, 0.0), cfg=cfg_load05)
    s_lin = 10.0 ** (m_base["gnb1"]["rsrp"] / 10.0)
    i_lin = 10.0 ** (m_base["gnb2"]["rsrp"] / 10.0)
    n0_lin = 10.0 ** (compute_noise_power_re(30.0, 7.0) / 10.0)
    expected_sinr_load05 = 10.0 * math.log10(s_lin / (0.5 * i_lin + n0_lin))
    assert abs(m_load05["gnb1"]["sinr"] - expected_sinr_load05) < 0.01
    assert abs(m_load05["gnb1"]["sinr"] - m_base["gnb1"]["sinr"]) > 1.0

    # 3. shadowing.seed: changing seed dynamically updates delta RSRP to match compute_shadowing (kills O15)
    cfg_sh1 = copy.deepcopy(base_cfg)
    cfg_sh1["channel"]["shadowing"]["enabled"] = True
    cfg_sh1["channel"]["shadowing"]["seed"] = 12345
    m_sh1 = measure("ue1", (600.0, 0.0), cfg=cfg_sh1)
    sh_expected1 = compute_shadowing("ue1", "gnb1", base_seed=12345, los=False)
    delta_rsrp1 = m_sh1["gnb1"]["rsrp"] - m_base["gnb1"]["rsrp"]
    assert abs(delta_rsrp1 - sh_expected1) < 1e-4

    cfg_sh2 = copy.deepcopy(base_cfg)
    cfg_sh2["channel"]["shadowing"]["enabled"] = True
    cfg_sh2["channel"]["shadowing"]["seed"] = 87654
    m_sh2 = measure("ue1", (600.0, 0.0), cfg=cfg_sh2)
    sh_expected2 = compute_shadowing("ue1", "gnb1", base_seed=87654, los=False)
    delta_rsrp2 = m_sh2["gnb1"]["rsrp"] - m_base["gnb1"]["rsrp"]
    assert abs(delta_rsrp2 - sh_expected2) < 1e-4
    assert abs(delta_rsrp1 - delta_rsrp2) > 0.01

    # 4. RSRQ clamping: at x=1190m, raw RSRQ < -43.0 dB is clamped to -43.0 dB (kills O12)
    m_1190 = measure("ue1", (1190.0, 0.0), cfg=base_cfg)
    assert m_1190["gnb1"]["rsrq"] == -43.0
    raw_rsrq = compute_rsrq(
        rsrp_dbm=compute_rsrp(1190.0),
        rsrp_interferers_dbm=[compute_rsrp(10.0)],
        n0_dbm=compute_noise_power_re(30.0, 7.0),
        load=1.0,
        clamp=False,
    )
    assert raw_rsrq < -43.0
    assert m_1190["gnb1"]["rsrq"] != raw_rsrq

