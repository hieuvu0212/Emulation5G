"""Unit and Conformance Tests for Task T0.5: Radio Channel Model (N0, SINR, RSRQ, Shadowing).

References:
- 3GPP TR 38.901 Table 7.4.1-1: UMa Pathloss Model.
- 3GPP TS 38.215 §5.1.3: Reference Signal Received Quality (RSRQ).
- Review 13 §5.2 Benchmark Table.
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


def test_shadowing_statistical_distribution_10000_samples():
    """Verify log-normal shadowing distribution over 10,000 samples has zero mean and std dev ~ sigma (within ±5%)."""
    sigma = 6.0
    samples = []
    base_seed = 12345
    for i in range(10000):
        # generate samples with varied ue names
        s = compute_shadowing(f"ue_{i}", "gnb1", base_seed=base_seed, los=False, sigma_nlos_db=sigma)
        samples.append(s)

    mean_val = statistics.mean(samples)
    std_val = statistics.stdev(samples)

    assert abs(mean_val) < 0.15, f"Shadowing mean {mean_val:.4f} should be approximately 0.0"
    assert abs(std_val - sigma) / sigma < 0.05, f"Shadowing std {std_val:.4f} should be within 5% of sigma {sigma}"


def test_frequency_isolation_between_enb_and_gnb():
    """Verify frequency isolation: eNB on 1.835 GHz does not interfere with gNB on 2.55 GHz."""
    fc_gnb = 2.55   # Band n41
    fc_enb = 1.835  # Band 3

    assert is_co_channel(fc_gnb, fc_gnb) is True
    assert is_co_channel(fc_gnb, fc_enb) is False

    # SINR when eNB is filtered out:
    n0_dbm = compute_noise_power_re(scs_khz=30.0, noise_figure_db=7.0)
    rsrp_serving = -78.91
    # If eNB is not in interferers list, SINR is clean
    sinr_no_interf = compute_sinr(rsrp_serving, [], n0_dbm)
    assert abs(sinr_no_interf - (rsrp_serving - n0_dbm)) < 0.01
    assert sinr_no_interf > 40.0


def test_t02b_rsrp_regression_preserved():
    """Regression check: RSRP calculation remains backwards compatible with Task T0.2b (P39)."""
    # eNB band 3 at d=500m
    d3d, _, pl_nlos = compute_pathloss_uma(d2d_m=500.0, fc_ghz=1.835)
    p_tx_re_enb = 46.0 - 10.0 * math.log10(100 * 12)  # 100 PRBs
    rsrp_enb_500m = p_tx_re_enb - pl_nlos
    assert abs(rsrp_enb_500m - (-109.10)) < 0.05, f"Expected -109.10 dBm for eNB at 500m, got {rsrp_enb_500m:.2f}"

