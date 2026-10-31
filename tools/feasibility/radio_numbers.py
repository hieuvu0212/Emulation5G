#!/usr/bin/env python3
"""Emu5G - Script Tính toán Thông số Vô tuyến Chuẩn hóa (Radio Parameters Calculation).

Tính toán suy hao đường truyền (Pathloss) và RSRP theo mô hình 3GPP TR 38.901 UMa
tại băng tần n41 (fc = 2.55 GHz).
"""

import math
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

# Tham số cấu hình trạm gNB và kênh truyền (Băng n41)
FC_GHZ = 2.55           # Tần số sóng mang n41 (2550 MHz)
H_BS = 25.0             # Chiều cao trạm gNB (m)
H_UT = 1.5              # Chiều cao thiết bị UE (m)
P_TX_DBM = 46.0         # Tổng công suất phát gNB: 40W = 46.0 dBm
N_PRB = 273             # Số PRB (Băng thông 100 MHz, SCS 30 kHz)
N_RE_PER_PRB = 12       # 12 RE / PRB
N_RE_TOTAL = N_PRB * N_RE_PER_PRB  # 3276 REs

def compute_radio_values():
    delta_h = H_BS - H_UT
    c = 3.0e8
    # Điểm gãy d'BP (m)
    d_bp_prime = 4.0 * (H_BS - 1.0) * (H_UT - 1.0) * (FC_GHZ * 1e9) / c
    p_tx_re_dbm = P_TX_DBM - 10.0 * math.log10(N_RE_TOTAL)

    results = {}
    for d2d in (50.0, 1000.0):
        d3d = math.hypot(d2d, delta_h)
        # PL_LOS
        if d2d <= d_bp_prime:
            pl_los = 28.0 + 22.0 * math.log10(d3d) + 20.0 * math.log10(FC_GHZ)
        else:
            pl_los = (28.0 + 40.0 * math.log10(d3d) + 20.0 * math.log10(FC_GHZ)
                      - 9.0 * math.log10(d_bp_prime**2 + delta_h**2))
        
        # PL_NLOS' (TR 38.901 Table 7.4.1-1: 13.54 + 39.08 log10(d3D) + 20 log10(fc) - 0.6(h_UT - 1.5))
        pl_nlos_prime = 13.54 + 39.08 * math.log10(d3d) + 20.0 * math.log10(FC_GHZ) - 0.6 * (H_UT - 1.5)
        pl_nlos = max(pl_los, pl_nlos_prime)
        rsrp_dbm = p_tx_re_dbm - pl_nlos
        results[int(d2d)] = {
            "d3d": d3d,
            "pl_los": pl_los,
            "pl_nlos": pl_nlos,
            "rsrp": rsrp_dbm
        }
    return d_bp_prime, p_tx_re_dbm, results

def main():
    d_bp, p_tx_re, res = compute_radio_values()
    print("=== THÔNG SỐ VÔ TUYẾN CHUẨN HÓA BĂNG n41 (fc = 2.55 GHz) ===")
    print(f"Khoảng cách điểm gãy d'BP: {d_bp:.2f} m")
    print(f"Công suất phát trên mỗi RE (P_tx_RE): {p_tx_re:.2f} dBm (chính xác: {p_tx_re:.5f} dBm)")
    print(f"Khoảng cách 50 m:  PL_NLOS = {res[50]['pl_nlos']:.2f} dB,  RSRP = {res[50]['rsrp']:.2f} dBm")
    print(f"Khoảng cách 1000 m: PL_NLOS = {res[1000]['pl_nlos']:.2f} dB, RSRP = {res[1000]['rsrp']:.2f} dBm")

if __name__ == "__main__":
    main()
