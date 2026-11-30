<div align="center">

# Emu5G — 5G SA & 4G LTE EPC Protocol Emulation Studio

**Trình giả lập ngăn xếp báo hiệu 5G Standalone (3GPP Rel-16) & 4G LTE EPC chạy trên socket mạng thật, mật mã 3GPP thuần Python, ASN.1 PER/UPER và kiểm chứng Wireshark/tshark đạt 0 gói lỗi.**

[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![3GPP Rel-16](https://img.shields.io/badge/3GPP-Release%2016-0EA5E9?style=flat-square)](https://www.3gpp.org/)
[![Tests](https://img.shields.io/badge/Tests-522%20Passed%20%7C%200%20Warnings-10B981?style=flat-square)](#xác-minh-chất-lượng--wireshark)
[![Wireshark](https://img.shields.io/badge/Wireshark%20tshark-0%20Malformed%20%7C%20Valid%20CRC32c-1679A7?style=flat-square&logo=wireshark&logoColor=white)](#mở-trace-pcapng-bằng-wireshark--tshark)
[![License](https://img.shields.io/badge/License-All%20Rights%20Reserved-EF4444?style=flat-square)](./LICENSE)

[**Xem Live Web Showcase**](https://hieuvu0212.github.io/Emulation5G/) · [**Mở Interactive RF Studio (Trực tiếp trên trình duyệt)**](https://hieuvu0212.github.io/Emulation5G/studio.html) · [**Hồ sơ Nghiệm thu**](./REVIEW_REQUEST.md)

</div>

---

## Tổng quan

**Emu5G** là nền tảng mô phỏng thực (**Real-Socket Emulation**, không phải discrete-event simulation) cho mạng di động **5G SA** và **4G LTE EPC**, phục vụ nghiên cứu, đào tạo và phân tích chuyên sâu Control Plane / User Plane theo chuẩn **3GPP**.

### Điểm khác biệt cốt lõi
- **Đa tiến trình socket thật trên loopback `127.0.0.x`:** Hơn **15 thực thể mạng độc lập** (`UE`, `DualModeUE`, `gNB`, `en-gNB`, `eNB`, `AMF`, `AUSF`, `UDM`, `SMF`, `UPF`, `PCF`, `MME`, `SGW`, `PGW`, `HSS`, `PCRF`, `P-CSCF`, `AirProcess`) giao tiếp qua socket TCP, UDP, HTTP/JSON SBI và GTP-U thật.
- **Môi trường vô tuyến vật lý (`AirProcess`):** Mô hình suy hao kênh truyền **3GPP TR 38.901 UMa**, quảng bá MIB/SIB định kỳ theo ngưỡng nhạy thu, tranh chấp PRACH Msg1, và kích hoạt đo lường tự phát Event A3 / B1 / MDT.
- **Mật mã 3GPP tính toán thật:** Milenage (`TS 35.206/208`), hàm dẫn xuất khóa KDF (`TS 33.501` gồm `FC=0x74` cho N26 Handover & `FC=0x73` cho Idle; `TS 33.401 Annex A.15 FC=0x1C` cho EN-DC `S-KgNB`), bảo vệ toàn vẹn `128-NIA2` (AES-CMAC) và mã hóa `128-NEA2` (AES-CTR) trên cả NAS lẫn PDCP.
- **Mã hóa chuẩn dây truyền 100% (`pycrate`):** ASN.1 PER/UPER cho NR-RRC, LTE-RRC, NGAP, S1AP, XnAP, X2AP; TLV cho 5GS/EPS NAS; PFCP N4; GTPv2-C (S11/S5-C/S10/N26); GTPv1-U kèm QFI Extension Header; Diameter S6a/Rx/Gx và SIP RFC 3261.
- **Kiểm chứng khách quan bằng Wireshark / `tshark`:** Xuất `.pcapng` chuẩn Exported PDU (linktype 252) và SCTP CRC32c little-endian; **0 `_ws.malformed`** và **0 `sctp.checksum.status == 0`** trên toàn bộ kịch bản thực tế.
- **Precision RF Lab Web Studio:** Giao diện Dark Instrument + Swiss Lab Light, bản đồ RF kéo thả UE/Cell trực tiếp, lớp phủ RSRP Heatmap & MDT, Procedure Inspector kèm 16-byte Hex Dump và **285 bản tin 3GPP có giải thích tiếng Việt**.

---

## Kiến trúc Mạng Thực tế (`127.0.0.x`)

```mermaid
flowchart LR
    UE["UE / DualModeUE<br/>10.45.0.2"] -->|Uu NR/LTE-RRC| AIR["AirProcess<br/>TR 38.901 UMa"]
    AIR --> GNB["gNB / en-gNB<br/>127.0.0.2..3"]
    AIR --> ENB["eNB / MeNB<br/>127.0.0.20 / .30"]

    GNB -->|N2 NGAP| AMF["AMF<br/>127.0.0.5"]
    GNB -->|N3 GTP-U| UPF["UPF<br/>127.0.0.7"]
    AMF -->|SBI| AUSF["AUSF / UDM<br/>127.0.0.8..9"]
    AMF -->|N11 SBI| SMF["SMF<br/>127.0.0.4"]
    SMF -->|N4 PFCP| UPF
    PCF["PCF<br/>127.0.0.6"] -->|N7 SBI| SMF

    AMF <-->|N26 UDP GTPv2-C| MME["MME<br/>127.0.0.21"]
    ENB <-->|X2AP / EN-DC| GNB
    ENB -->|S1-MME S1AP| MME
    MME -->|S6a Diameter| HSS["HSS<br/>127.0.0.24"]
    MME -->|S11 GTPv2-C| SGW["SGW<br/>127.0.0.22"]
    SGW -->|S5-C / S5-U| PGW["PGW<br/>127.0.0.23"]
    ENB -->|S1-U GTP-U| SGW

    UPF -->|N6 SIP| PCSCF["P-CSCF IMS<br/>127.0.0.26"]
    PGW -->|SGi SIP| PCSCF
    PCSCF -->|N5 HTTP| PCF
    PCSCF -->|Rx Diameter| PCRF["PCRF<br/>127.0.0.25"]
    PCRF -->|Gx Diameter| PGW
```

---

## Phạm vi Thủ tục Đã Hoàn thiện (Stories 0–10)

| Nhóm | Nội dung & Thủ tục 3GPP đã kiểm chứng trên socket thật |
|---|---|
| **Story 0–1 (Radio & RACH)** | Mô hình sóng TR 38.901 UMa, MIB/SIB1..5, Tiêu chuẩn S & R, RACH 4 bước (Msg1–Msg4), RRC Setup. |
| **Story 2 (5G SA Registration)** | Initial Registration, 5G-AKA (UDM/AUSF/AMF/UE), SUCI ECIES, NAS/AS Security (`128-NIA2/NEA2`), UE Capability Transfer. |
| **Story 3 (PDU Session & UP)** | SMF/UPF PFCP N4 Association & Session, DRB/SDAP, GTP-U N3 QFI Extension Header, ICMP Ping E2E, Modification & Release. |
| **Story 4 (Idle / Paging)** | RRC_IDLE / RRC_INACTIVE Resume, UPF DL Buffering, PFCP Session Report, NGAP/RRC Paging & Service Request. |
| **Story 5 (5G Mobility)** | Event A1..A6/B1/B2, Xn Handover + Continuous Ping + Mobility Registration Update (TAU), N2 Handover. |
| **Story 6 (Failure & Timers)** | RLF & RRC Reestablishment, Registration Reject Causes, Auth MAC/Synch Failure (AUTS), NAS Timers (`T3510/T3512/T3517/T3550/T3560`), Deregistration. |
| **Story 7 (4G LTE EPC)** | Full 4G Initial Attach (ESM Info trước S6a ULR), ECM-IDLE/DDN/Paging/4-byte Service Request, Inter-MME TAU (UDP S10), 3 kiểu Detach, X2 & S1 Handover, **4G VoLTE IMS & Dedicated Bearer QCI=1**. |
| **Story 8 (VoNR & EPS Fallback)** | **5G VoNR** (SIP over GTP-U N3/N6, P-CSCF → PCF N5 → SMF → 5QI=1/QFI=2/DRB2 → BYE teardown), **EPS Fallback** (RRC Redirection `eutraFrequency=1850` và Inter-RAT **UDP GTPv2-C N26 Handover** `133..136` + `MobilityFromNRCommand`). |
| **Story 9 (RF Studio UI)** | Web Dashboard Precision RF Lab (Dark/Light), Interactive Spatial Map, RSRP Heatmap, Procedure Inspector, SVG/PNG Export, Static Web Showcase. |
| **Story 10 (EN-DC & MDT)** | **EN-DC Option 3x** (Event B1 `PCI=10`, `derive_s_kgnb`, X2AP `SgNBAddition`, S1-U DL Split Bearer), **Immediate & Logged MDT** (`SecurityModeComplete` gate trước `UEInformationRequest-r16`, đẩy điểm đo lên Canvas). |

---

## Hướng dẫn Sử dụng

### 1. Trải nghiệm ngay trên Trình duyệt (Không cần cài đặt)
- **Live Showcase (Scroll-Craft):** https://hieuvu0212.github.io/Emulation5G/
- **Interactive RF Studio (Chạy tĩnh trực tiếp):** https://hieuvu0212.github.io/Emulation5G/studio.html

### 2. Cài đặt và Chạy Cục bộ (Python 3.12)
```powershell
git clone https://github.com/hieuvu0212/Emulation5G.git
cd Emulation5G
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

#### Chạy Web Dashboard (Chế độ nhanh, không cần khởi chạy Core NFs)
```powershell
python -m emu5g.web --no-live-nodes
# Mở trình duyệt tại: http://127.0.0.100:8080
```

#### Chạy Full Live 5G Core Đa tiến trình
Mở các cửa sổ terminal riêng (dừng sạch bằng `Ctrl+C`):
```powershell
python -m emu5g.udm
python -m emu5g.ausf
python -m emu5g.upf
python -m emu5g.smf
python -m emu5g.pcf
python -m emu5g.amf
python -m emu5g.web
```

#### Chạy bằng Docker / Render Cloud
```bash
docker build -t emu5g-studio .
docker run -p 8080:8080 emu5g-studio
```
*(Đã kèm sẵn [`Dockerfile`](./Dockerfile) và [`render.yaml`](./render.yaml) hỗ trợ `--allow-public-bind` cho Render / Railway / Fly.io).*

---

## Chạy Kịch bản Thực tế & Xuất File `.pcapng`

| Kịch bản | Lệnh chạy & giữ lại `.pcapng` trong `.\out_pcap\` |
|---|---|
| **5G VoNR (5QI=1 + SIP)** | `pytest tests/test_t8_1_real_stack.py -q --basetemp .\out_pcap` |
| **5G → 4G EPS Fallback (Redirection & N26 HO)** | `pytest tests/test_t8_2_real_stack.py -q --basetemp .\out_pcap` |
| **5G EN-DC Option 3x (Dual Connectivity)** | `pytest tests/test_t10_1_endc_real_stack.py -q --basetemp .\out_pcap` |
| **5G Immediate & Logged MDT** | `pytest tests/test_t10_2_mdt_real_stack.py -q --basetemp .\out_pcap` |
| **5G Xn & N2 Handover + Ping + TAU** | `pytest tests/test_t5_e2e_real_stack.py -q --basetemp .\out_pcap` |
| **4G VoLTE IMS & Dedicated Bearer QCI=1** | `pytest tests/test_t7_5_real_stack.py -q --basetemp .\out_pcap` |
| **4G X2 & S1 Handover** | `pytest tests/test_t7_4_real_stack.py -q --basetemp .\out_pcap` |
| **Toàn bộ Test Suite (522 tests)** | `pytest tests -q -p no:cacheprovider -W error::RuntimeWarning -W error::pytest.PytestUnraisableExceptionWarning` |

---

## Mở Trace `.pcapng` bằng Wireshark / `tshark`

Để Wireshark giải mã chuẩn **0 malformed** và kiểm tra đúng SCTP CRC32c:
1. **Analyze → Enabled Protocols...**: bật `mac_nr_udp` và `mac_lte_udp`.
2. **Edit → Preferences → Protocols → SCTP**: chọn **Checksum type = `CRC-32c`**.
3. **Edit → Preferences → Protocols → NAS-EPS**: bỏ tích `Try to detect and decode 5G/EPS null-ciphered...`.

Hoặc kiểm tra bằng dòng lệnh `tshark`:
```powershell
tshark -r .\out_pcap\<ten_file>.pcapng `
  -o nas-eps.null_decipher:FALSE `
  -o sctp.checksum:crc32c `
  --enable-heuristic mac_nr_udp `
  --enable-heuristic mac_lte_udp
```

---

## Xác minh Chất lượng & Wireshark

- **Toàn bộ bộ kiểm thử:** **522/522 passed**, `0 RuntimeWarning`, `0 PytestUnraisableExceptionWarning`.
- **Wireshark/tshark trên toàn bộ 8 kịch bản PCAPNG mới nhất** (`endc_option3x`, `x2_handover`, `s1_handover`, `t10_2_mdt`, `t8_1_vonr`, `t8_2_fallback_handover`, `t8_2_fallback_redirection`, `volte_real_stack`): **0 `_ws.malformed`**, **0 `sctp.checksum.status == 0`**.
- **Tài liệu kỹ thuật chi tiết:** [`SPEC.md`](./SPEC.md) · [`PLAN.md`](./PLAN.md) · [`TASKS.md`](./TASKS.md) · [`COVERAGE.md`](./COVERAGE.md) · [`DESIGN.md`](./DESIGN.md) · [`REVIEW_REQUEST.md`](./REVIEW_REQUEST.md).

---

## Bản quyền & Giấy phép (License)

**Copyright © 2025–2026 Vũ Trung Hiếu ([@hieuvu0212](https://github.com/hieuvu0212)). All Rights Reserved.**

Dự án này phát hành dưới giấy phép **[Proprietary Source-Available — All Rights Reserved](./LICENSE)** *(không phải MIT)*:

- Mã nguồn được công khai trên GitHub **chỉ để xem, tham khảo và đánh giá kỹ thuật**.
- Mọi hành vi **sao chép, lấy mã nguồn, chỉnh sửa, cải biến, tạo sản phẩm phái sinh hoặc phân phối lại** (dù phi thương mại hay thương mại) **đều phải xin phép và nhận được sự đồng ý bằng văn bản trước của tác giả**.
- Khi đã được tác giả đồng ý bằng văn bản, bên sử dụng **bắt buộc phải ghi rõ tên tác giả gốc (`Vu Trung Hieu` / `@hieuvu0212`), liên kết tới kho mã nguồn gốc và giữ nguyên tệp [`LICENSE`](./LICENSE)**.

Liên hệ xin phép sử dụng / hợp tác: **hieuvu021205@gmail.com**
