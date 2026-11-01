# REVIEW_LOG.md — Nhật ký nghiệm thu Emu5G

Reviewer: Claude. Người viết code: Antigravity. Reviewer không sửa SPEC/PLAN/TASKS/COVERAGE, chỉ đề xuất.
Mọi script và file đo của reviewer nằm trong `review/`. Chạy lại được bằng các lệnh ở mục 1.3.

---

# Review 1: Đặc tả và kế hoạch

Ngày: 2026-10-31. Commit được review: `74f19d8` (nhánh `main`).

## Kết luận: **CHƯA ĐẠT**

Chưa được bắt đầu viết mã nguồn. Có 5 lý do chặn:

1. **PLAN §3 ("Verbatim Output") không tái lập được và có số sai.** Với Milenage, giá trị f1 PLAN ghi `4a911c07d007a650` không khớp TS 35.208 Test Set 1 (giá trị đúng là `4a9ffac354dfafb3`). Thư viện sinh ra output đó (CryptoMobile) không cài được trên máy này. Đưa nguyên văn hex của PLAN vào Wireshark thì **3/11 gói báo Malformed** (NGSetupRequest, InitialUEMessage, RRCSetupComplete), 1 gói PFCP báo `IE wrongly encoded`, và "GTP-U header" thực ra là Echo Request chứ không phải G-PDU có QFI.
2. **Không có task nào dựng srsRAN/Open5GS để lấy trace thật.** Vậy mà COVERAGE có cả một cột "Đã so sánh trace thật" và Task 7.4 dẫn tới `docs/ref`, một thư mục chưa có ai tạo. Máy này cũng chưa có WSL và Docker.
3. **Kiến trúc chưa đủ để làm Story 0 và chưa phải emulation thật ở Uu.** Cổng bị trùng (gNB và UPF cùng UDP 2152, SMF và UPF cùng 8805, MME/SGW/PGW cùng 2123, hai gNB cùng 38422). Uu là TCP điểm–điểm nên không có môi trường quảng bá, không có tranh chấp RACH khi có 2 UE. Không có tầng PDCP, nên "bảo mật AS thật" không thực hiện được.
4. **Chế độ "đi từng bước" xung đột với timer NAS thật.** T3560 và T3550 là 6 s, nên người học dừng lại đọc là timer hết hạn. PLAN không có đồng hồ ảo.
5. **COVERAGE thiếu và sai tên bản tin bắt buộc.** Ví dụ: SIB3/SIB4/SIB5 của NR bị gán nhãn theo kiểu đánh số của LTE (đã kiểm bằng ASN.1 TS 38.331). Thiếu LTE SIB6/7, các sự kiện A1/A2/A4/A5/A6/B1/B2, IMS Registration cho VoLTE, Identity/Auth Failure của 4G… (xem mục 3, G4).

---

## 1. Môi trường đo và cách chạy lại

### 1.1 Môi trường

| Thành phần | Giá trị đo thật |
|---|---|
| Python | 3.12.8 (`py -0p` → `C:\Users\Admin\AppData\Local\Programs\Python\Python312\python.exe`) |
| venv | `review/.venv` (đã bị `.gitignore` dòng 1 `.venv/` bỏ qua) |
| pycrate | 0.8.1 (PyPI) |
| cryptography | 50.0.2 · pycryptodome 4.2.0 · pypdf (chỉ để đọc Sườn PDF) |
| CryptoMobile | **Không cài được.** PyPI: `No matching distribution found for CryptoMobile`. Cài từ GitHub P1sec: `error: Microsoft Visual C++ 14.0 or greater is required` khi build `pycomp128` |
| Wireshark/tshark | **Máy chưa có.** Không có `C:\Program Files\Wireshark\tshark.exe`. Theo yêu cầu người dùng, reviewer đã cài Wireshark **4.6.9** x64 (SHA256 `bf9b5ce8…5878cf`, khớp `SIGNATURES-4.6.9.txt`) vào **`D:\Tools\Wireshark`** để không tốn ổ C (282 MB). Mọi lệnh tshark dưới đây dùng đường dẫn này |
| WSL / Docker | Chưa có (`wsl.exe -l -v` chỉ in trang trợ giúp; không có `docker`) |

### 1.2 File reviewer tạo

| File | Việc |
|---|---|
| `review/r1_plan_snippets.py` | Chạy lại nguyên văn đoạn mã PLAN Test 1–2, giải mã ngược hex PLAN Test 3/4/5/6/11 |
| `review/r1_codec_check.py` | Mã hóa → giải mã → mã hóa lại 8 bản tin reviewer yêu cầu, ghi `review/r1_msgs.json` |
| `review/r1_pcap.py` | Dựng 4 pcapng theo PLAN §2 vào `review/out/` (Exported PDU, Eth/IPv4/SCTP có CRC32c, UDP, GSMTAP, TCP) |
| `review/r1_crypto_check.py` | Milenage tự cài bằng `cryptography`, so với TS 35.208 Test Set 1, và chuỗi KDF 5G |
| `review/r1_scope_check.py` | Đọc ASN.1 SIB2–5 NR, LTE DL-CCCH; đo thời gian import; tính RSRP theo PLAN §4.2; bốc 10 dòng spot-check |

### 1.3 Lệnh chạy lại (PowerShell, đứng ở `D:\InternViettel\Emu5G`)

```powershell
$env:PYTHONIOENCODING="utf-8"; $P="review\.venv\Scripts\python.exe"; $T="D:\Tools\Wireshark\tshark.exe"
& $P review\r1_plan_snippets.py
& $P review\r1_codec_check.py          # phải in 8 dòng [OK ] + dòng mẫu docx
& $P review\r1_pcap.py
& $T -r review\out\r1_ok.pcapng -Y _ws.malformed | Measure-Object -Line          # Lines = 0
& $T -r review\out\r1_plan_hex.pcapng -Y _ws.malformed | Measure-Object -Line    # Lines = 3
& $P review\r1_crypto_check.py
& $P review\r1_scope_check.py
```

---

## 2. Đã đo và xác nhận đúng

### 2.1 pycrate mã hóa/giải mã được cả 8 bản tin yêu cầu (dựng đủ trường bắt buộc, không dùng giá trị mặc định rỗng)

Output nguyên văn của `r1_codec_check.py`:

```
[OK ] NR MIB: 3 byte, re-encode ==  4b6604
[OK ] NR SIB1: 74 byte, re-encode ==  6c811590104004020000020000002030088400120820649082801800003104044b35de01b82010000040400020921080...
[OK ] NR RRCSetupRequest: 6 byte, re-encode ==  1b4b4b4b4b46
[OK ] NR UECapabilityInformation: 18 byte, re-encode ==  4c8203800000e0100001001014400004d000
      container bên trong giải mã lại: bands = [41, 78]
[OK ] 5GS Registration Request: 23 byte, parse err=0  7e004179000d0100f1100000000000000000102e02f0f0
[OK ] NGAP InitialUEMessage: 70 byte, re-encode ==  000f404200000500550002000100260018177e004179000d0100f1100000000000000000102e02f0f00079000f4000f1...
[OK ] LTE SIB2: 25 byte, re-encode ==  00000c61bf6c8160ca0a700200000801817f65ab96d0c2c1c0
[OK ] S1AP InitialContextSetupRequest: 101 byte, re-encode ==  000900610000060000000200010008000200010042000a1805f5e1006002faf08000180013000034000e050009240f80...
      mẫu docx §3.10 giải mã OK, re-encode == gốc
```

* SIB1 có `cellSelectionInfo`, `cellAccessRelatedInfo`, `si-SchedulingInfo` (SIB2–5), `servingCellConfigCommon` (có `rach-ConfigCommon`, TDD pattern) và `ue-TimersAndConstants`. Tức là đủ những gì SPEC Story 0 cần.
* UECapabilityInformation lồng `UE-NR-Capability` qua OCTET STRING container, giải mã được cả hai lớp.
* Registration Request: SUCI null-scheme, PLMN 001/01, `5GS registration type = initial registration`, FOR = 1, UE security capability. Wireshark hiện đúng `Registration request`.
* Hex S1AP InitialContextSetupRequest trong `1_ServiceRequest_MO_Call.docx` §3.10 giải mã được và mã hóa lại khớp từng byte.

**So với PLAN:** PLAN chỉ thử MIB và RRCSetupRequest/RRCSetup/RRCSetupComplete của NR, NGSetupRequest và InitialUEMessage, Registration/Authentication Request, PFCP, GTP-U, và LTE MIB. PLAN **không thử** SIB1, UECapabilityInformation, LTE SIB2 và S1AP InitialContextSetupRequest. Reviewer đã thử bốn bản tin đó: **cả 4 đều chạy được**.

### 2.2 PLAN Test 1, 2, 4, 11 khớp từng byte

```
== PLAN Test 1: RRCSetupRequest  hex = 12468acf1346 | PLAN ghi: 12468acf1346
== PLAN Test 2: RRCSetup         CellGroupConfig = 0000 | RRCSetup hex = 284000100000 | PLAN ghi: 0000 / 284000100000
   NR MIB 2a0004: decode OK, re-encode == gốc
   LTE MIB 68c010: decode OK, re-encode == gốc  (dl-Bandwidth n50)
```

### 2.3 Cách đóng gói pcapng chạy được và tshark nhận đúng tên giao thức

`review/out/r1_ok.pcapng` gồm 12 gói. RRC và NAS đi qua Exported PDU (linktype 252, tag 12 = tên dissector). NGAP và S1AP đi qua Eth + IPv4 (proto 132) + SCTP DATA, PPID 60/18, CRC32c đúng. PFCP đi qua UDP 8805. GTP-U G-PDU có PDU Session Container đi qua UDP 2152. LTE RRC còn được đóng thêm một lần qua GSMTAP.

```
1 exported_pdu:nr-rrc MIB
2 exported_pdu:nr-rrc SIB1
3 exported_pdu:nr-rrc RRC Setup Request
4 exported_pdu:nr-rrc UE Capability Information
5 exported_pdu:nas-5gs Registration request
6 eth:ethertype:ip:sctp:ngap:ngap:nas-5gs InitialUEMessage, Registration request [RRCEstablishmentCause=mo-Signalling]
7 exported_pdu:lte_rrc SystemInformation [ SIB2 ]
8 eth:ethertype:ip:sctp:s1ap InitialContextSetupRequest
9 eth:ethertype:ip:sctp:s1ap InitialContextSetupRequest
10 eth:ethertype:ip:udp:gsmtap:lte_rrc SystemInformation [ SIB2 ]
11 eth:ethertype:ip:udp:pfcp PFCP Association Setup Request
12 eth:ethertype:ip:udp:gtp:ip:icmp:data Echo (ping) request  id=0x0001, seq=1/256, ttl=64
----- -Y _ws.malformed  => số dòng: 0
----- expert >= warning: (rỗng)
sctp.checksum.status (-o sctp.checksum:crc32c): 6→2, 8→2, 9→2   (2 = Good)
GTP-U: Next extension header type: PDU Session container (0x85) / PDU Type: UL PDU SESSION INFORMATION (1) / QoS Flow Identifier (QFI): 1
```

### 2.4 Milenage và KDF: làm bằng `cryptography` được, không cần CryptoMobile

```
Milenage TS 35.208 Test Set 1
  OPc  tính=cd63cb71954a9f4e48a5994e37a02baf  chuẩn=cd63cb71954a9f4e48a5994e37a02baf  KHỚP
  f1   tính=4a9ffac354dfafb3  chuẩn=4a9ffac354dfafb3  KHỚP   | PLAN ghi 4a911c07d007a650 -> SAI
  f1s  tính=01cfaf9ec4e871e9  chuẩn=01cfaf9ec4e871e9  KHỚP
  f2   tính=a54211d5e3ba50bf  chuẩn=a54211d5e3ba50bf  KHỚP
  f3   tính=b40ba9a3c58b2a05bbf0d987b21bf8cb  KHỚP
  f4   tính=f769bcd751044604127672711c6d3441  KHỚP
  f5   tính=aa689c648370  KHỚP          f5s  tính=451e8beca43b  KHỚP
RFC 4231 TC2 HMAC-SHA-256: KHỚP
```

Như vậy hướng đi của Task 0.1 (thuần Python, dùng `cryptography`) là khả thi. Riêng chuỗi KDF 5G (K_AUSF → K_gNB) đã tính được, nhưng **chưa có vector chuẩn để so** (xem G9).

### 2.5 Phần đã đúng trong tài liệu

* Mã PPID SCTP trong PLAN §2.1 đúng: NGAP 60, S1AP 18, XnAP 61, X2AP 27. Wireshark nhận ra NGAP/S1AP theo PPID 60/18 (mục 2.3).
* Tên trường MIB, SIB1, RRCSetupComplete, RRCReject, `suspendConfig` và `UE-TimersAndConstants` trong SPEC khớp ASN.1 TS 38.331 trong pycrate:
  ```
  RRCSetupComplete-IEs: ['selectedPLMN-Identity', 'registeredAMF', 'guami-Type', 's-NSSAI-List', 'dedicatedNAS-Message', ...]
  RRCReject-IEs: ['waitTime', ...]      SuspendConfig: ['fullI-RNTI', 'shortI-RNTI', 'ran-PagingCycle', 'ran-NotificationAreaInfo', 't380', ...]
  UE-TimersAndConstants: ['t300', 't301', 't310', 'n310', 't311', 'n311', 't319']
  UL-CCCH c1: ['rrcSetupRequest', 'rrcResumeRequest', 'rrcReestablishmentRequest', 'rrcSystemInfoRequest']
  ```
* Kênh logic gán trong COVERAGE cho các dòng 11, 13, 68, 69, 87 (RRCResume và RRCReestablishment nằm trên DL-DCCH) đều đúng.
* Công thức S (TS 38.304 §5.2.3.2), R (TS 38.304 §5.2.4.6) và A3 (TS 38.331 §5.5.4.4) trong PLAN §4.3 có dạng đúng. NR-ARFCN 510000 ↔ 2550 MHz cũng đúng (ΔF_Global 5 kHz, thuộc raster n41).
* Có đủ Story 0–7 (và thêm Story 8). README chỉ có **một** chỗ ghi trạng thái.
* Git: remote `origin` trỏ đúng `https://github.com/hieuvu0212/Emulation5G.git`, nhánh `main`, `HEAD` = `origin/main` = `74f19d8`, working tree sạch (đã `git fetch` và so `git ls-remote`).

---

## 3. Phải sửa (xếp theo mức nguy hiểm)

| # | Mức | Vấn đề | Tự kiểm lại bằng |
|---|---|---|---|
| G1 | **Chặn** | PLAN §3 có "output thật" không tái lập được: f1 sai, 3 hex Malformed, PFCP lỗi IE, GTP-U không phải G-PDU, CryptoMobile không cài được, không ghi phiên bản thư viện | `r1_crypto_check.py`; `tshark -r review\out\r1_plan_hex.pcapng -Y _ws.malformed` → 3 dòng |
| G2 | **Chặn** | Không có task dựng srsRAN (ZMQ) + Open5GS lấy trace thật; máy chưa có WSL/Docker; `docs/ref` không tồn tại | `Select-String -Path TASKS.md -Pattern "srsRAN|Open5GS"` → chỉ trúng tiêu đề cột của COVERAGE |
| G3 | **Chặn** | Kiến trúc: cổng trùng trên một IP; Uu dạng TCP điểm–điểm (không quảng bá, không tranh chấp RACH); không có PDCP nên không có bảo mật AS thật; định dạng trace thiếu trường | Mục G3 bên dưới (đã thử bind cổng trùng → lỗi 10048) |
| G4 | **Cao** | COVERAGE thiếu bản tin bắt buộc và sai tên/giao thức (SIB3/4/5 NR, LTE Reestablishment, dòng 54/62/74/84/132…) | `r1_scope_check.py` mục (a), (b) |
| G5 | **Cao** | Bước "đi từng bước" chặn NF trong khi timer NAS vẫn chạy theo đồng hồ thật | Đọc PLAN §6.3: không có chữ "đồng hồ"/"clock" |
| G6 | **Cao** | Đặc tả pcapng: NR RRC qua GSMTAP không tồn tại trong Wireshark 4.6.9; tiêu chí "malformed = 0" một mình không đủ; chưa định nghĩa xuất SBI/HTTP; chưa quyết định NAS mã hóa NEA2 sẽ hiện ra sao | `tshark -r review\out\r1_nr_gsmtap.pcapng` → NR MIB bị giải mã thành LTE MIB, vẫn 0 malformed |
| G7 | **Cao** | Thứ tự Story 2: UE Capability đặt **trước** AS SMC, trái TS 38.331 §5.6.1.1. Ngoài ra còn các thứ tự sai khác (4G ULR/ESM Info, S1 HO) | Bảng spot-check mục 4 |
| G8 | Trung bình | Mô hình vô tuyến: hệ số NLOS 39.03 (chuẩn là 39.08); con số nghiệm thu −70/−110 dBm không khớp chính công thức của PLAN (−78.8/−127.9); chưa định nghĩa chọn LOS/NLOS; SINR trộn dB với tuyến tính; chưa có task cho R-criterion và A1/A2/A4/A5/A6/B1/B2 | `r1_scope_check.py` mục (d) |
| G9 | Trung bình | TASKS: tiêu chí không đo được; lệnh tshark Task 1.1 sai tên trường (exit 4); số lần phát lại timer sai; task quá to; thử 2 UE xếp quá muộn; thiếu task SUCI ECIES và test vector Annex C.4; "KDF vector Annex A" không có số để so | `tshark -r review\out\r1_ok.pcapng -Y "nr-rrc.rrcSetupRequest"` → exit 4 |
| G10 | Trung bình | SPEC lẫn "cách làm"; story chưa theo mẫu (vì sao ưu tiên / kiểm độc lập / Given-When-Then); tiêu chí "< 3 s" lệch giữa SPEC và TASKS; ca biên chưa đủ (UE lạ, SQN khi chạy lần hai, collector chết) | Mục G10 |
| G11 | Thấp | Thư mục git thứ hai `Emu5G/.git_admin` (có `objects/`, `index`, remote cùng URL) | `Test-Path Emu5G\.git_admin` → True |

---

### G1. PLAN §3 có số liệu không tái lập được

**Vấn đề**

PLAN §3 ghi "Kết quả thực tế (Verbatim Output)". Reviewer chạy lại thì thấy:

| PLAN | Đo lại | Nguồn chuẩn |
|---|---|---|
| §3.6 `f1 (MAC-A) OK: 4a911c07d007a650` | f1 = `4a9ffac354dfafb3`. 7 giá trị còn lại khớp | TS 35.208 §4.3 Test Set 1 |
| §3.6 output của `test_Milenage.py` ("1000 full Milenage testsets in 2.248 seconds") | Script này thuộc CryptoMobile, mà CryptoMobile không cài được (PyPI không có; build từ nguồn cần MSVC). Chính Task 0.1 cũng nói phải bỏ C compiler | — |
| Test 3 RRCSetupComplete `…dedicatedNAS-Message 7e0041010203` | tshark: `5GS mobile identity Length: 515` → `[Malformed Packet: NAS-5GS]` | TS 24.501 §8.2.6 |
| Test 5 NGSetupRequest | tshark: `NGSetupRequest[Malformed Packet]`. pycrate vẫn giải mã được, nhưng mã hóa lại **khác** gốc. Thiếu `SupportedTAList` và `DefaultPagingDRX` hợp lệ (đều là IE bắt buộc) | TS 38.413 §9.2.6.1 |
| Test 6 InitialUEMessage | `InitialUEMessage, Registration request[Malformed Packet]`, vì NAS-PDU bên trong là `7e0041010203` | TS 38.413 §9.2.5.1 |
| Test 7 Registration Request `7e004170000400000000` | `5GS registration type: Unknown (0)`, `Type of identity: No identity (0)`. Đây là đối tượng mặc định rỗng, chưa phải Initial Registration | TS 24.501 §9.11.3.7, §9.11.3.4 |
| Test 8 Authentication Request | `ngKSI = 7` ("no key available"). Mạng không được gán giá trị này | TS 24.501 §9.11.3.32 |
| Test 9 PFCP Session Establishment Request | `F-SEID … [Expert Info (Error/Protocol): IE wrongly encoded]`, `Node ID 0.0.0.0` | TS 29.244 §7.5.2 |
| Test 10 GTP-U `30010000aabbccdd` | Wireshark: `Echo request` (type 1). Không phải G-PDU (0xFF) và không có PDU Session Container/QFI | TS 29.281 §5.1, TS 38.415 §5.5.2 |
| Test 4 MIB `subCarrierSpacingCommon scs15or60` | Cell trong PLAN §4.1 là n41 SCS 30 kHz, nên MIB phải là `scs30or120` | TS 38.331 MIB |
| Không có danh sách thư viện và phiên bản | pycrate 0.8.1 in ra `CryptoMobile Python module not found, unable to handle 5G NAS security`, tức pycrate **không tự xử lý NAS có bảo vệ** | — |

Rủi ro: tài liệu ghi "OK" ở chỗ thực ra sai. Ai tin PLAN thì sẽ dùng các hex này làm "đáp án" cho test và test xanh trên dữ liệu hỏng.

**File cần sửa**

| Thứ tự | File | Việc | Mới/sửa |
|---|---|---|---|
| 1 | `PLAN.md` §3 | Thay toàn bộ output bằng output chạy lại từ script có trong repo. Mỗi test ghi lệnh chạy, phiên bản thư viện và kết quả tshark | sửa |
| 2 | `requirements.txt` | Ghim phiên bản: `pycrate==0.8.1`, `cryptography==50.0.2`, `pytest`; không có CryptoMobile | mới |
| 3 | `tools/feasibility/` (hoặc `tests/feasibility/`) | Đưa các script thử vào repo để ai cũng chạy lại được | mới |
| 4 | `PLAN.md` §3.6 | Ghi rõ: Milenage tự cài, so với TS 35.208 Test Set 1–6 (dán bảng giá trị chuẩn kèm số mục) | sửa |

**Cách code**

Luồng xử lý: script dựng giá trị → `to_uper()`/`to_aper()`/`to_bytes()` → giải mã lại → mã hóa lại và so bằng → ghi pcapng → `tshark -Y _ws.malformed` → dán output vào PLAN.

Chữ ký (chỉ mô tả, không cần thân hàm):
```python
def roundtrip(obj: "ASN1Obj", val, codec: Literal["uper", "aper"]) -> bytes: ...
    # set_val -> encode -> decode -> encode lại; raise nếu khác. Trả bytes.
def tshark_check(pcap: Path, expect_protocols: list[str]) -> tuple[int, list[str]]: ...
    # trả (số gói malformed, danh sách frame.protocols); test dùng cả hai giá trị
```
Quy ước duy nhất: mọi hex dán vào PLAN phải đi qua `tshark_check` và cho ra `(0, đúng giao thức)`.

Cách đã LOẠI BỎ: đừng dùng `pycrate` decode "không ném lỗi" làm bằng chứng hợp lệ. NGSetupRequest của PLAN vẫn decode được bằng pycrate, nhưng Wireshark báo Malformed và mã hóa lại thì khác gốc. Cũng đừng dùng đối tượng NAS mặc định của pycrate (`FGMMRegistrationRequest()` khi chưa `set_val`): nó cho ra registration type 0 và "No identity".

**⚠️ Bẫy bảo mật**
* Khóa K/OP trong file thử chỉ được dùng giá trị của TS 35.208. Không bao giờ ghi K/OPc của SIM thật vào repo hay vào trace.
* So RES*/MAC phải dùng `hmac.compare_digest`, không dùng `==`.

**⚠️ Bẫy dữ liệu và lỗi**
* pycrate không xử lý NAS bảo vệ (security header 1–4) khi thiếu CryptoMobile. Phải tự bọc/gỡ header bảo vệ (MAC 4 byte, SQN, COUNT, BEARER = 1 cho 3GPP access, DIRECTION) theo TS 24.501 §4.4.3.
* Trong pycrate, BIT STRING ghi dạng `(giá_trị, số_bit)` và NULL ghi bằng `0`. Viết `None` sẽ ném `invalid value, None` (đã gặp với `soundingRS-UL-ConfigCommon`).

**Cách test**
```powershell
& $P tools\feasibility\run_all.py ; & $T -r out\feasibility.pcapng -Y _ws.malformed | Measure-Object -Line   # Lines = 0
& $P -m pytest tests/test_crypto.py -v      # Test Set 1..6 đều PASS, f1(TS1) == 4a9ffac354dfafb3
```
Phép đo phủ định: đổi 1 byte trong AUTN của vector thử thì test MAC phải FAIL.

**Xong là khi nào**
Mọi khối "Verbatim Output" trong PLAN đều chạy lại được bằng một lệnh có trong repo và ra đúng từng byte. `tshark -Y _ws.malformed` ra 0 dòng trên toàn bộ hex trong PLAN. Có `requirements.txt` ghim phiên bản. Cập nhật trạng thái trong README.

---

### G2. Không có task lấy trace thật (srsRAN ZMQ + Open5GS)

**Vấn đề**
COVERAGE có cột "Đã So sánh Trace Thật (srsRAN/Open5GS)" cho cả 138 dòng, và quy tắc nghiệm thu ở đầu COVERAGE đòi đủ dấu ✅. Nhưng trong TASKS **không có task nào** dựng srsRAN/Open5GS, nên cột này sẽ không bao giờ tích được. Task 7.4 so với `docs/ref`, một thư mục không tồn tại và không task nào tạo ra. Máy hiện chưa có WSL và Docker, trong khi Open5GS và srsRAN cần Linux (SCTP, TUN).

**File cần sửa**

| Thứ tự | File | Việc | Mới/sửa |
|---|---|---|---|
| 1 | `TASKS.md` | Thêm **Task 0.0** (xếp đầu hoặc song song với 0.1): dựng tham chiếu, xuất 4 pcap tham chiếu vào `docs/ref/` | sửa |
| 2 | `PLAN.md` | Thêm mục "Môi trường tham chiếu": WSL2 Ubuntu 24.04, Open5GS (phiên bản), srsRAN Project gNB + srsUE (phiên bản), chạy ZMQ, lệnh bắt gói | sửa |
| 3 | `docs/ref/` | `ref_5g_registration.pcapng`, `ref_5g_pdu_session.pcapng`, `ref_4g_attach.pcapng`, `ref_volte_dedicated.pcapng` (hoặc ghi rõ nguồn công khai thay thế) kèm `README.md` ghi nguồn và phiên bản | mới |
| 4 | `COVERAGE.md` | Cột "trace thật" ghi tên file và số frame đối chiếu, không chỉ đánh dấu | sửa |

**Cách code**
Luồng: srsUE ⇄(ZMQ)⇄ srsRAN gNB ⇄(SCTP N2)⇄ Open5GS AMF… → `tcpdump -i any` (N2/N3/N4/SBI). RRC lấy từ pcap MAC-NR của gNB (`pcap` trong cấu hình gNB) → `docs/ref/*.pcapng`.
Mỗi bản tin Emu5G có cặp đối chiếu: `(file_ref, frame_no)`. Script so sánh cần chữ ký:
```python
def compare_ie_tree(emu: Path, ref: Path, msg: str) -> list[str]  # trả danh sách IE có ở ref mà thiếu ở emu
```
Tham số không được đổi:

| Tham số | Giá trị | Vì sao |
|---|---|---|
| PLMN | 001/01 | Trùng với cấu hình Emu5G để so được từng IE |
| Khóa thuê bao | K/OPc của TS 35.208 Test Set 1 | So được RAND/AUTN/RES* với vector đã biết |
| NEA/NIA | NEA0 + NIA2 khi bắt tham chiếu | Để Wireshark đọc được NAS sau SMC |

Cách đã LOẠI BỎ: cài Open5GS bản Windows. Không có bản chính thức, và SCTP trên Windows chính là lý do PLAN phải giả lập.

**⚠️ Bẫy bảo mật**
* Open5GS mặc định nghe trên nhiều địa chỉ; WebUI có tài khoản admin mặc định. Chỉ bind 127.0.0.x trong WSL và đổi mật khẩu WebUI.
* Không tải image Docker hay script cài đặt từ nguồn không chính thức.

**⚠️ Bẫy dữ liệu và lỗi**
* srsUE ZMQ cần đúng tỉ lệ mẫu và băng thông giữa gNB và UE; sai thì UE không bắt được SSB và trace rỗng. Kiểm bằng: trace có MIB/SIB1.
* Trace thật có NAS bị mã hóa nếu bật NEA2. Phải bắt tham chiếu với NEA0.

**Cách test**
```bash
tshark -r docs/ref/ref_5g_registration.pcapng -Y "ngap || nas-5gs" | wc -l   # > 0
tshark -r docs/ref/ref_5g_registration.pcapng -Y _ws.malformed | wc -l       # 0
```

**Xong là khi nào**
Có 4 pcap tham chiếu với nguồn và phiên bản ghi rõ. COVERAGE có cột trỏ tới frame. Task 0.0 được xếp trước Task 0.6. Nếu không dựng được WSL thì phải ghi trong PLAN nguồn trace công khai thay thế và tác giả của nó; không được để cột đó trống.

---

### G3. Kiến trúc tiến trình, cổng, Uu và trace chưa đủ cho Story 0, và chưa phải emulation thật ở Uu/AS

**Vấn đề**
1. **Cổng trùng trên một IP.** Bảng PLAN §1.2 cho gNB và UPF cùng `UDP 2152`, SMF và UPF cùng `8805` (PFCP thường bind cả hai phía), MME/SGW/PGW cùng `2123`, hai gNB cùng `TCP 38422`. Đo thật trên Windows: bind trùng `127.0.0.2:2152` → `10048 Only one usage of each socket address…`. Bind `127.0.0.2:2152` và `127.0.0.7:2152` cùng lúc thì chạy được. Vậy cách sửa là mỗi NF một địa chỉ loopback riêng.
2. **Uu là "TCP 38401" điểm–điểm.** MIB/SIB/Paging là quảng bá. Tranh chấp RACH (Msg4 Contention Resolution, SPEC Story 1) chỉ xảy ra khi 2 UE dùng chung tài nguyên PRACH. Với một kết nối TCP riêng mỗi UE thì không bao giờ có tranh chấp, nên ca biên "2 UE" của SPEC không kiểm được ở lớp RACH.
3. **Không có PDCP/RLC/MAC trên Uu** (framing là "4 byte độ dài + UPER"). Vì vậy RRC SecurityModeCommand không thật sự bật MAC-I/ciphering trên SRB1/2. Câu "bảo mật tính toán thật" trong README chỉ đúng cho NAS.
4. **Chưa nói tiến trình nào sở hữu mô hình kênh và đồng hồ** (SFN, chu kỳ SSB 20 ms, T_reselection, TTT). UE nhận MIB/SIB phụ thuộc RSRP nhưng không rõ ai tính.
5. **Định dạng sự kiện trace (PLAN §5) thiếu:** `ue_id`/`supi` (không phân biệt được 2 UE), `run_id` (không phân biệt được lần chạy), `channel` (BCCH-BCH, UL-CCCH… mà pcap bắt buộc phải có để chọn dissector), `direction`/`event` (NF phát cả khi gửi lẫn khi nhận nên mỗi bản tin sẽ bị ghi 2 lần), nguồn của `sequence_num` khi có nhiều tiến trình, địa chỉ IP/cổng cho pcap, `schema_version`, và kiểu sự kiện "tính toán" (bước tính S).
6. Danh sách tiến trình trong README/SPEC thiếu PCF (có trong sơ đồ), PGW, PCRF, P-CSCF/IMS (cần cho VoLTE Story 7 và Sườn §7.3.4–7.3.6).

Kết luận cho câu hỏi "có đủ làm Story 0 không": **chưa đủ**. Thiếu môi trường Uu quảng bá, chủ sở hữu mô hình kênh và đồng hồ, cấu hình USIM (IMSI, K, OPc, danh sách PLMN cho chọn PLMN), và trường `channel` trong sự kiện.
Kết luận cho câu hỏi "có thật sự là emulation không": tiến trình riêng ✔ (theo thiết kế). Socket thật ✔. Mã hóa ASN.1/TLV thật ✔ (đã chứng minh ở mục 2.1). Mật mã NAS ✔ (khả thi, mục 2.4). **Bảo mật AS ✘. Môi trường Uu ✘.** SCTP ✘ được thay bằng TCP; ràng buộc này chấp nhận được nếu ghi rõ.

**File cần sửa**

| Thứ tự | File | Việc | Mới/sửa |
|---|---|---|---|
| 1 | `PLAN.md` §1.2 | Thêm cột "IP loopback" cho từng NF (ví dụ UE 127.0.0.1x, gNB1 127.0.0.2, gNB2 127.0.0.3, AMF .5, SMF .4, UPF .7, AUSF .8, UDM .9, PCF .10, eNB .20, MME .21, SGW .22, PGW .23, HSS .24, PCRF .25, P-CSCF .26, collector .100) | sửa |
| 2 | `PLAN.md` §1 | Thêm tiến trình **"Air" (kênh vô tuyến)**: gNB/eNB và UE nối vào Air; Air phát quảng bá, áp RSRP, gộp PRACH để tạo tranh chấp | sửa |
| 3 | `PLAN.md` mới §1.4 | Ngăn xếp Uu tối thiểu: PDCP (SN, COUNT, MAC-I bằng NIA2, ciphering bằng NEA2) trên SRB1/2/DRB; RLC/MAC chỉ ở mức logic | sửa |
| 4 | `PLAN.md` §5 | Viết lại schema sự kiện (bên dưới) và nói rõ: collector gán `seq`; NF chỉ phát khi **gửi** | sửa |
| 5 | `SPEC.md`/`README.md` | Danh sách thực thể có thêm PCF, PGW, PCRF, P-CSCF | sửa |

**Cách code**
Luồng: `radio_config.yaml` → Air (tính PL/RSRP theo vị trí UE ở từng tick) → chuyển frame của gNB đến các UE có RSRP > ngưỡng giải mã → UE. Mọi NF đều gửi sự kiện tới collector qua `TCP 127.0.0.100:9999`.
```python
@dataclass
class TraceEvent:            # schema_version = 1
    run_id: str              # uuid mỗi lần chạy; "chạy lần hai" phân biệt bằng trường này
    ts_sim_ms: int           # đồng hồ ảo (G5), không phải đồng hồ máy
    src: str; dst: str       # "UE#1", "gNB#1", "AMF"
    ue: str | None           # SUPI hoặc "UE#n" để tách 2 UE
    iface: str               # Uu | N2 | N3 | N4 | SBI | Xn | S1-MME | S11 | S6a | Gx | Rx
    proto: str               # nr-rrc | lte-rrc | nas-5gs | nas-eps | ngap | s1ap | xnap | x2ap | pfcp | gtpu | gtpv2 | diameter | http2 | sip
    channel: str | None      # dissector name khi proto là RRC: "nr-rrc.bcch.bch", "nr-rrc.ul.ccch", ...
    name: str
    raw_hex: str             # bytes đúng như trên dây (NAS đã bảo vệ nếu có)
    plain_hex: str | None    # NAS sau khi gỡ bảo vệ, để giải mã sư phạm
    kind: Literal["msg", "state", "calc", "timer"]
    l4: dict | None          # {"src": "127.0.0.2:38412", "dst": ..., "ppid": 60}
# collector: def accept(ev: TraceEvent) -> int   # gán seq tăng dần duy nhất, trả seq
```
Hợp đồng: **chỉ collector** biết cách biến `TraceEvent` thành frame pcapng (G6). NF không tự dựng Ethernet/SCTP. `decode_tree` do collector tính từ `raw_hex`, không do NF gửi lên; nếu NF gửi cây tự viết thì cây có thể lệch với bytes thật.

Cách đã LOẠI BỎ:
* `SO_REUSEADDR` để "chia sẻ" cổng 2152 trên Windows. Trên Windows tùy chọn này cho phép socket sau cướp cổng, gói đến socket nào là không xác định.
* Mỗi UE một kết nối TCP thẳng tới gNB. Không có tranh chấp RACH, không có quảng bá theo vùng phủ.

**⚠️ Bẫy bảo mật**
* Mọi socket chỉ bind `127.0.0.x`, không bao giờ `0.0.0.0`. Collector nhận JSON tùy ý, Web UI có nút điều khiển; mở ra LAN là ai cũng điều khiển được.
* Collector parse sự kiện bằng `json.loads` có giới hạn kích thước dòng (ví dụ 1 MiB). Không dùng `pickle`/`eval`.
* Trace có chứa K_gNB (`SecurityKey` trong InitialContextSetupRequest). Ghi rõ đây là khóa thử và không dùng khóa SIM thật.

**⚠️ Bẫy dữ liệu và lỗi**
* TCP là dòng byte: phải đọc đủ 4 byte độ dài rồi `readexactly(n)`. `recv(4096)` sẽ cắt hoặc dính bản tin.
* Nếu collector chết, NF không được treo: gửi trace qua hàng đợi không chặn, đầy thì bỏ và đếm số sự kiện bị bỏ.
* Hai UE: C-RNTI, RAN-UE-NGAP-ID, AMF-UE-NGAP-ID, TEID và 5G-GUTI phải cấp theo bộ đếm riêng ở từng NF; kiểm không trùng.

**Cách test**
```powershell
& $P -m pytest tests/test_ports.py -v        # khởi động tất cả NF, mọi (ip,port) khác nhau, không lỗi 10048
& $P -m pytest tests/test_air_rach.py -v     # 2 UE chọn cùng preamble -> đúng 1 UE thắng Contention Resolution, UE kia làm lại RACH
& $P -m pytest tests/test_pdcp.py -v         # sửa 1 bit payload SRB1 sau SMC -> bên nhận báo integrity failure
```

**Xong là khi nào**
PLAN có bảng IP+cổng không trùng, có tiến trình Air, có PDCP tối thiểu và schema sự kiện như trên. TASKS có task cho Air/PDCP, xếp trước Task 0.6.

---

### G4. COVERAGE thiếu bản tin bắt buộc và có tên, giao diện hoặc thứ tự sai

**Vấn đề — sai tên/nội dung (đã đo)**

| Dòng | COVERAGE ghi | Đúng là | Nguồn và bằng chứng |
|---|---|---|---|
| 4 | SIB2 "Intra-frequency Cell Reselection" | SIB2 = thông tin chọn lại **chung** + tần số phục vụ + intra-freq không theo cell lân cận | ASN.1: `SIB2: ['cellReselectionInfoCommon','cellReselectionServingFreqInfo','intraFreqCellReselectionInfo',…]`; TS 38.331 §6.3.1 |
| 5 | SIB3 "Inter-frequency" | SIB3 = **danh sách cell lân cận cùng tần số** | `SIB3: ['intraFreqNeighCellList','intraFreqExcludedCellList',…]` |
| 6 | SIB4 "Inter-RAT E-UTRA" | SIB4 = **khác tần số NR** | `SIB4: ['interFreqCarrierFreqList',…]` |
| 7 | SIB5 "Other System Information" | SIB5 = **khác hệ thống E-UTRA** | `SIB5: ['carrierFreqListEUTRA','t-ReselectionEUTRA',…]` |
| SPEC Story 0 | "SIB2 (cùng tần số), SIB3 (khác tần số), SIB4 (khác hệ thống E-UTRA), SIB5" | Như 4 dòng trên. SPEC đang dùng cách đánh số của LTE (Sườn §4.3.5: LTE SIB3 chung, SIB4 lân cận cùng tần số, SIB5 khác tần số, SIB6 UTRA, SIB7 GERAN) | Sườn §4.3.5 |
| 138 | "RRCConnectionReestablishmentRequest / **Setup** / Complete" | Không có bản tin "…Setup". Đúng là `RRCConnectionReestablishment` (DL-CCCH), kèm `…Reject` | ASN.1: `LTE DL-CCCH c1: ['rrcConnectionReestablishment','rrcConnectionReestablishmentReject','rrcConnectionReject','rrcConnectionSetup']`; TS 36.331 §5.3.7 |
| 74 | "Service Request (**mt-Access**)" | `mt-Access` là `establishmentCause` của RRC. NAS Service Request mang `Service type = mobile terminated services` | TS 24.501 §9.11.3.50; TS 38.331 EstablishmentCause |
| 54 | DL NAS Transport — giao thức "5GSM" | DL NAS Transport là **5GMM** (§8.2.11), chở 5GSM PDU Session Establishment Accept (§8.3.2) | TS 24.501 |
| 62 | "PDU Session Release Request/Command/Complete — N1/N2/N4" (1 dòng) | Phải tách: 5GSM Release Request → Nsmf_PDUSession_UpdateSMContext → PFCP Session Deletion Req/Rsp → NGAP PDUSessionResourceReleaseCommand → RRCReconfiguration → PDUSessionResourceReleaseResponse → 5GSM Release Complete | TS 23.502 §4.3.4.2 |
| 84 | "HandoverRequired / Request / RequestAck / Command" | Thiếu **HandoverNotify** (SPEC có), Uplink/Downlink RANStatusTransfer | TS 23.502 §4.9.1.3; TS 38.413 §8.4 |
| 132 | "S1AP HandoverRequired / Command / Request / Notify" | Sai thứ tự và thiếu bản tin: Required → Request → **RequestAcknowledge** → Command → eNB/MME StatusTransfer → Notify | TS 23.401 §5.5.1.2.2; Sườn §6.5 |
| 110→111 | ULR/ULA đứng trước ESM Information | ESM Information (bước 6) đứng **trước** Update Location (bước 8) | TS 23.401 §5.3.2.1 |
| Tiêu đề "S7" | Nhóm 92–94 ghi "S7 Dịch vụ thoại 5G VoNR" trong khi cột Story ghi Story 8 | Đổi nhãn thành S8 | — |
| README | "138 bản tin" | 37/138 dòng gộp nhiều bản tin bằng dấu "/" (đếm bằng grep), nên số bản tin thật lớn hơn và mỗi dòng không tích riêng được | `grep -E "^\| *[0-9]+ *\|[^|]*/" COVERAGE.md \| wc -l` → 37 |

**Vấn đề — thiếu bản tin bắt buộc**

| Nhóm | Thiếu |
|---|---|
| Quảng bá LTE | **LTE SIB6, SIB7** (ASN.1 có: `SIB6/SIB7 tồn tại: True True`); PSS/SSS/PBCH của LTE; dòng sự kiện tính **S** và **R** (cả NR và LTE) |
| NAS 4G | **Identity Request/Response**, **Authentication Failure (MAC/Synch + AUTS) / Authentication Reject**, Security Mode Reject. Story 2 cũng thiếu Security Mode Reject của 5G |
| Đo đạc | MeasurementReport **A1, A2, A4, A5, A6, B1, B2** (SPEC §3.1 có nhắc, COVERAGE và TASKS chỉ có A3); `measConfig` của LTE (`RRCConnectionReconfiguration` chứa measConfig); MeasurementReport của LTE (Sườn §3.4.3–3.4.4); Measurement Gap (TASKS 7.3 có nhắc nhưng không có dòng) |
| Phiên dữ liệu 5G | **Nsmf_PDUSession_UpdateSMContext** (TS 23.502 §4.3.2.2.1 bước 15), PFCP Session Deletion |
| Idle 5G | Nsmf_UpdateSMContext (deactivate) + PFCP Session Modification khi AN Release (TS 23.502 §4.2.6); RNA Update; Namf_N1N2MessageTransfer trong luồng paging |
| Handover | XnAP/X2AP `UEContextRelease` (4G), RRCReconfigurationComplete tại cell đích, Nsmf_UpdateSMContext + PFCP Modification khi Path Switch |
| 4G Idle | **RRCConnectionRelease**, S1AP UEContextReleaseRequest, S11 Release Access Bearers Request/Response |
| VoLTE | **SIP REGISTER / 401 / REGISTER / 200 trên 4G (IMS Registration)**; ESM **Activate Dedicated EPS Bearer Context Request/Accept** (Sườn §7.3.10, 7.3.16); UplinkNASTransport/ULInformationTransfer; Rx AAR/AAA, Gx RAR/RAA (Sườn §7.3.4–7.3.6, 7.3.19); BYE / E-RAB Release / Deactivate EPS Bearer |
| SUCI | Không có dòng/task cho giải che SUCI (ECIES Profile A/B), trong khi SPEC Story 2 đòi "SUCI bảo mật mã hóa bằng khóa công khai" |

**File cần sửa**: `COVERAGE.md` (sửa tên, thêm dòng, **mỗi dòng đúng 1 bản tin**, thêm cột "Mục 3GPP" và cột "Kênh/dissector"); `SPEC.md` Story 0 (mô tả SIB2–5 của NR); `SPEC.md` §3.3 L0 (thêm SIB6, SIB7), L7 (IMS Registration). Không có code.

**Cách code (cách viết lại COVERAGE)**

| Cột mới | Ví dụ | Vì sao |
|---|---|---|
| Mục 3GPP | `TS 38.331 §6.2.2 RRCSetupRequest` | Bắt buộc theo yêu cầu "mỗi nhận xét ghi nguồn"; cho phép kiểm từng dòng |
| Dissector | `nr-rrc.ul.ccch` | Đây chính là tham số pcap (G6); sai là Wireshark giải nhầm |
| Frame tham chiếu | `ref_5g_registration.pcapng#12` | G2 |

Cách đã LOẠI BỎ: giữ dòng gộp "A / B / C". Một dấu ✅ cho 3–8 bản tin là ✅ sai, đúng loại nguy hiểm nhất theo checklist nghiệm thu.

**⚠️ Bẫy bảo mật**: không có.
**⚠️ Bẫy dữ liệu và lỗi**: tên bản tin phải chép từ ASN.1/TS, không từ trí nhớ. Kiểm bằng `getattr(NR, 'SIB5')._cont.keys()` như `r1_scope_check.py`.

**Cách test**
```powershell
& $P tools\coverage_lint.py     # mỗi dòng RRC: tên tồn tại trong *_MessageType của pycrate; không dòng nào chứa " / "
```
**Xong là khi nào**: COVERAGE không còn dòng gộp; đủ các bản tin ở bảng "thiếu" bên trên; mọi dòng có mục 3GPP và dissector; README cập nhật tổng số bản tin thật.

---

### G5. Chế độ "đi từng bước" và timer thật

**Vấn đề**: PLAN §6.3 cho NF chặn ở `wait_for_step()` trước khi gửi. Trong lúc đó, ở AMF T3560 (6 s) và T3550 (6 s), ở UE T3510 (15 s) và T300 vẫn chạy theo đồng hồ thật. Người học dừng 10 s để đọc cây giải mã là timer hết hạn, bản tin bị phát lại, kịch bản đổi nhánh. Story 6 (kiểm timer) và chế độ học từng bước không cùng tồn tại được. PLAN cũng dùng hai kênh: trace qua TCP 9999 và bước qua WebSocket.

**File cần sửa**: `PLAN.md` §6.3, thêm §8 "Đồng hồ ảo"; `TASKS.md` Task 0.2/0.3.

**Cách code**
```python
class SimClock:                       # một nguồn duy nhất, do collector (hoặc tiến trình "clock") giữ
    def now_ms(self) -> int: ...
    def call_at(self, t_ms: int, cb) -> TimerHandle: ...   # mọi timer 3GPP đăng ký ở đây
    def pause(self) -> None: ...; def resume(self) -> None: ...
# NF: timer = clock.call_at(clock.now_ms() + T3560_MS, on_t3560_expiry)
```
Hợp đồng: **không NF nào** được dùng `asyncio.sleep`/`time.time` cho timer 3GPP. Khi ở chế độ từng bước, đồng hồ dừng, nên timer cũng dừng.
Cách đã LOẠI BỎ: tăng tất cả timer lên 1 giờ khi bật chế độ từng bước. Làm vậy thì Story 6 sai giá trị chuẩn, và người học thấy giá trị timer khác chuẩn.

**⚠️ Bẫy bảo mật**: lệnh `step`/`pause` chỉ nhận từ 127.0.0.1.
**⚠️ Bẫy dữ liệu và lỗi**: số lần phát lại phải theo chuẩn, không phải "4 lần cho mọi timer" (xem G9).

**Cách test**
```powershell
& $P -m pytest tests/test_simclock.py -v   # pause 30 s đồng hồ thật giữa SMC Command và Complete -> 0 lần phát lại; bỏ pause, chặn Complete -> đúng 4 lần phát lại rồi hủy (lần hết hạn thứ 5)
```
**Xong là khi nào**: PLAN có đồng hồ ảo, TASKS có task tương ứng trước Task 0.3, test trên xanh.

---

### G6. Đặc tả xuất pcapng

**Vấn đề (đã đo)**
* PLAN §2.2 cho RRC "qua GSMTAP (UDP 4729) hoặc LINKTYPE_USER/mac-nr". Wireshark 4.6.9 **không có GSMTAP type cho NR RRC** (`tshark -G values` chỉ liệt kê tới type 20; 13 = LTE RRC). Thử thật: NR MIB đóng bằng GSMTAP type 13 bị giải mã thành `lte_rrc MasterInformationBlock (SFN=217)`, **0 malformed**. Đóng bằng type 0x18 thì ra `gsmtap:data`, cũng 0 malformed.
* NGAP chạy thẳng trên TCP 38412 có tiền tố 4 byte (đúng như runtime PLAN §1.2) thì tshark ra `eth:ethertype:ip:tcp:data`, **0 malformed**.
* ⇒ Tiêu chí "`_ws.malformed` = 0" trong SPEC §4 và TASKS **đúng ngay cả khi không giải mã được gì**. Phải thêm điều kiện về tên giao thức và tên bản tin.
* Chưa định nghĩa cách xuất SBI (HTTP/1.1 hay HTTP/2, cổng nào để Wireshark nhận), Diameter, GTPv2-C, SIP vào pcap.
* Chưa quyết định cách hiện NAS sau SMC: với 128-NEA2, Wireshark chỉ thấy dữ liệu đã mã hóa.

**File cần sửa**: `PLAN.md` §2; `SPEC.md` §4 (tiêu chí); `TASKS.md` Task 0.2.

**Cách code**: bảng ánh xạ duy nhất, đặt trong module xuất pcap của collector:

| `proto/channel` | Cách đóng gói | Vì sao không được đổi |
|---|---|---|
| `nr-rrc.*`, `lte-rrc.*` | Exported PDU (linktype 252), tag 12 = tên dissector (`nr-rrc.bcch.bch`, `nr-rrc.bcch.dl.sch`, `nr-rrc.ul.ccch`, `nr-rrc.dl.ccch`, `nr-rrc.ul.dcch`, `nr-rrc.dl.dcch`, `nr-rrc.pcch`, `lte_rrc.*` tương ứng) | Đã chứng minh chạy (mục 2.3). GSMTAP không có NR |
| `nas-5gs` / `nas-eps` đứng riêng | Exported PDU `nas-5gs` / `nas-eps` | Đã chạy (frame 5) |
| `ngap`/`s1ap`/`xnap`/`x2ap` | Eth+IPv4(132)+SCTP DATA, PPID 60/18/61/27, **CRC32c đúng, ghi little-endian** | `sctp.checksum.status = Good` (mục 2.3); TCP thô thì không giải mã |
| `pfcp` / `gtpu` / `gtpv2` | UDP 8805 / 2152 / 2123 với IP nguồn/đích là IP loopback của NF (G3) | Cổng chuẩn nên Wireshark tự nhận |
| `http2` (SBI) | Phải chọn: HTTP/1.1 JSON trên TCP 80 (Wireshark tự nhận) hoặc HTTP/2 prior-knowledge kèm preference decode-as ghi trong README | Cổng 8000–8004 không tự nhận |
| NAS sau SMC | Ghi 2 frame: bytes trên dây (đã bảo vệ) và Exported PDU `nas-5gs` chứa bản rõ, có comment pcapng `plaintext` | Wireshark không giải mã NEA2 |

```python
def to_pcap_frame(ev: TraceEvent) -> tuple[int, bytes]   # (linktype, frame) - nơi DUY NHẤT biết bảng trên
def check_pcap(path: Path, expected: list[tuple[str, str]]) -> None
    # expected = [(frame.protocols kết thúc bằng, _ws.col.Info chứa)]; raise nếu malformed > 0 hoặc expert >= warning
    # hoặc protocol/Info không khớp
```
Cách đã LOẠI BỎ: GSMTAP cho NR (không tồn tại); NGAP trên TCP thô (chỉ ra `data`); kiểm "0 malformed" một mình.

**⚠️ Bẫy bảo mật**: không ghi IP thật của máy vào pcap; chỉ dùng 127.0.0.x.
**⚠️ Bẫy dữ liệu và lỗi**: CRC32c của SCTP phải ghi little-endian (RFC 4960 phụ lục B; `r1_pcap.py` dòng `common[:8] + struct.pack('<I', crc)`). Tag 12 của Exported PDU phải có byte NUL và độ dài đệm về bội số 4.

**Cách test**
```powershell
& $T -r trace.pcapng -Y _ws.malformed | Measure-Object -Line                     # 0
& $T -r trace.pcapng -Y "_ws.expert.severity >= 6291456" | Measure-Object -Line  # 0 (warning trở lên)
& $T -r trace.pcapng -Y "data && !gtp" | Measure-Object -Line                    # 0: không gói nào rơi về "data"
& $P -m pytest tests/test_collector_pcap.py -v   # check_pcap với danh sách giao thức/Info mong đợi theo đúng thứ tự
```
Phép đo phủ định: đổi tag 12 của MIB thành `lte-rrc.bcch.bch` thì test phải FAIL (Info không khớp), dù malformed vẫn = 0.

**Xong là khi nào**: SPEC §4 và mọi task dùng bộ 3 điều kiện trên thay cho "malformed = 0"; PLAN §2 có bảng ánh xạ; quyết định SBI và NAS bản rõ được ghi lại.

---

### G7. Thứ tự bản tin trong Story 2 và Story 7

**Vấn đề**
* SPEC Story 2 và TASKS (Task 2.4 đứng trước 2.5, kèm lý do "cần biết năng lực UE trước khi cấu hình an ninh tầng AS") đặt UECapabilityEnquiry **trước** RRC SecurityModeCommand. TS 38.331 §5.6.1.1 ghi rằng mạng chỉ nên lấy năng lực UE **sau khi đã kích hoạt bảo mật AS**. Thứ tự đúng (TS 38.401 §8.1, TS 23.502 §4.2.2.2.2): InitialContextSetupRequest → SecurityModeCommand/Complete → UECapabilityEnquiry/Information (khi ICS Request không chở năng lực) → RRCReconfiguration (chở Registration Accept trong `dedicatedNAS-MessageList`) → RRCReconfigurationComplete → InitialContextSetupResponse → UERadioCapabilityInfoIndication.
* TASKS 2.5 không nói Registration Accept tới UE bằng bản tin RRC nào.
* 4G: ULR/ULA xếp trước ESM Information (xem G4).
* S1 HO: thứ tự trong dòng 132 sai (xem G4).

**File cần sửa**: `SPEC.md` Story 2 (thứ tự gạch đầu dòng), `TASKS.md` (đổi 2.4 ↔ phần AS SMC của 2.5, sửa lý do), `COVERAGE.md` dòng 35–42 và 109–111.
**Cách code**: tách Task 2.5 thành 2.5a "ICS Request + AS SMC", 2.5b "UE Capability", 2.5c "RRCReconfiguration + Registration Accept/Complete + ICS Response".
**⚠️ Bẫy bảo mật**: UECapabilityInformation gửi trước AS SMC thì đi bản rõ và không được bảo vệ toàn vẹn. Đó chính là lý do của quy định trên.
**⚠️ Bẫy dữ liệu và lỗi**: InitialContextSetupResponse phải gửi sau RRCReconfigurationComplete, nếu không thì AMF tưởng ngữ cảnh đã sẵn sàng khi SRB2 chưa có.
**Cách test**: `pytest tests/test_story2_order.py`, so thứ tự `_ws.col.Info` trong trace với danh sách trên và với `docs/ref/ref_5g_registration.pcapng` (G2).
**Xong là khi nào**: thứ tự trong SPEC, TASKS và COVERAGE khớp nhau và khớp TS 23.502 §4.2.2.2.2; ghi số mục 3GPP cạnh mỗi bước.

---

### G8. Mô hình vô tuyến

**Vấn đề (đã đo bằng `r1_scope_check.py` mục d)**

```
d2D=   50 m: PL_LOS=74.5  PL_NLOS(PLAN 39.03)=89.7  PL_NLOS(38.901 39.08)=89.8  -> RSRP(max)= -78.8 dBm, RSRP(chỉ LOS)= -63.6 dBm
d2D= 1000 m: PL_LOS=102.1 PL_NLOS(PLAN 39.03)=138.8 PL_NLOS(38.901 39.08)=138.9 -> RSRP(max)=-127.9 dBm, RSRP(chỉ LOS)= -91.3 dBm
```
* Hệ số PLAN ghi 39.03; TR 38.901 Bảng 7.4.1-1 (UMa NLOS) là **39.08**.
* TASKS 0.5 yêu cầu "≈ −70 dBm ở 50 m, ≈ −110 dBm ở 1000 m". Công thức của chính PLAN (46 dBm trải trên 273 PRB × 12 RE, `PL = max(LOS, NLOS)`) cho −78.8 và −127.9 dBm. Con số nghiệm thu không suy ra được từ công thức, và "≈" không có dung sai.
* `PL = max(PL_LOS, PL_NLOS)` nghĩa là **luôn dùng NLOS**. PLAN chưa định nghĩa xác suất LOS (TR 38.901 §7.4.2) hay cờ LOS theo vị trí; điểm gãy d'BP cũng không có.
* `SINR = RSRP/(ΣRSRP + N0)` cần làm phép tính ở dạng tuyến tính (mW). PLAN viết lẫn với dBm và không cho giá trị N0 (−174 dBm/Hz + NF). Chưa có công thức RSRQ = N·RSRP/RSSI (TS 38.215 §5.1.3).
* Shadowing có tương quan không gian nhưng không có seed, nên test không lặp lại được.
* SPEC §3.1 có R-criterion, A1–A6, B1/B2, RLM N310/T310, nhưng TASKS chỉ có S-criterion (0.6) và A3 (5.1).

**File cần sửa**: `PLAN.md` §4.2–4.3; `TASKS.md` 0.5 (con số), thêm Task 0.7 "Chọn lại cell (R-criterion, Treselection, Qhyst)", Task 5.1b "A1/A2/A4/A5/A6/B1/B2"; `config/radio_config.yaml` (thêm `los: bool`, `seed`, `noise_figure_db`).

**Cách code**
```python
def pathloss_uma_db(d2d_m: float, fc_ghz: float, h_bs: float, h_ut: float, los: bool) -> float
def rsrp_dbm(cell: Cell, ue_xy: tuple[float, float], rng: np.random.Generator) -> float
def rsrq_db(rsrp_dbm: float, rssi_dbm: float, n_prb: int) -> float      # 10log10(N) + RSRP - RSSI
def sinr_db(serving_dbm: float, interferers_dbm: list[float], noise_dbm: float) -> float  # cộng ở mW
```
Bảng tham số:

| Tham số | Giá trị | Vì sao |
|---|---|---|
| hệ số log d NLOS | 39.08 | TR 38.901 Bảng 7.4.1-1 |
| σSF | 4 dB LOS / 6 dB NLOS | như trên |
| seed | cố định trong config | test lặp lại được |

**⚠️ Bẫy bảo mật**: không có.
**⚠️ Bẫy dữ liệu và lỗi**: `q-RxLevMin` là giá trị IE × 2 dBm (−60 ↔ −120 dBm). Khi tính Srxlev phải nhân 2, nếu không thì cell nào cũng "suitable".
**Cách test**: `pytest tests/test_radio_model.py`: với `los=False`, không shadowing, PL(50 m) = 89.8 ± 0.1 dB và RSRP(1000 m) = −127.9 ± 0.1 dBm; với cùng seed thì chạy hai lần ra cùng chuỗi RSRP.
> **[Đính chính ở Review 2]** Con số −127.9 dBm ở trên là **sai do reviewer**: nó tính bằng hệ số 39.03 (hệ số sai của PLAN cũ), không phải 39.08. Với 39.08 ở 2.55 GHz, giá trị đúng là PL(50 m) = 89.76 dB, RSRP(50 m) = −78.91 dBm, RSRP(1000 m) = −128.07 dBm. Xem Review 2, mục R2-3.
**Xong là khi nào**: con số nghiệm thu suy ra được từ công thức trong PLAN, có dung sai; có task cho R-criterion và đủ các sự kiện đo.

---

### G9. TASKS: tiêu chí, lệnh test, thứ tự và kích cỡ

**Vấn đề (đã đo)**
1. **Lệnh test sai.** Task 1.1 dùng `tshark -Y "nr-rrc.rrcSetupRequest or nr-rrc.rrcSetup"` →
   `tshark: "nr-rrc.rrcSetupRequest" is not a valid protocol or protocol field.` (exit 4). Tên trường đúng là `nr-rrc.rrcSetupRequest_element` (đã chạy: trúng frame 3).
2. **Số lần phát lại sai.** Task 6.2 viết "mỗi timer phát lại tối đa 4 lần". Theo TS 24.501: T3550 và T3560 hủy ở lần hết hạn thứ 5 (tức 4 lần phát lại) ✔. Nhưng T3510 đi theo bộ đếm attempt tới 5 (§5.5.1.2.7), T3512 là timer chu kỳ, không có khái niệm phát lại, còn T3517 hết hạn thì hủy thủ tục.
3. **Tiêu chí không đo được**: 0.3 "hiển thị giao diện chuẩn thiết kế"; 0.5 "≈"; 2.2 "hoạt động đúng chuẩn"; 2.4 "đầy đủ cấu trúc tham số của thiết bị thật"; 4.1 "chuyển trạng thái chính xác"; 5.2 "không bị gián đoạn"; 7.3 "mượt mà"; 8.1 "mượt mà".
4. **KDF**: Task 0.1 đòi "vector thử KDF trong TS 33.501 Annex A". Annex A định nghĩa FC và tham số đầu vào (A.2 K_AUSF, A.4 RES*, A.6 K_SEAF, A.7 K_AMF, A.8, A.9) nhưng **không có giá trị số mong đợi**; tìm kiếm cũng không ra. Phải ghi nguồn vector khác (TS 33.501 Annex C.4 cho SUCI; vector KDF lấy từ trace Open5GS ở G2, hoặc từ tài liệu có số mục cụ thể).
5. **Task quá to, đề xuất tách**: 0.3 (UI + WebSocket + step + export), 2.2 (SBI ×4 + SUCI + 5G-AKA + 2 nhánh lỗi), 2.5 (xem G7), 6.2 (lỗi bảo mật + 5 timer + Deregistration), 7.2 (toàn bộ L0–L2 của 4G), 7.3 (Paging + TAU ×2 + Detach ×2 + X2 + S1 + gap), 8.2.
6. **Thứ tự**: thử 2 UE, NF chết và chạy lần hai nằm ở Task 8.2 (cuối cùng), trong khi chúng quyết định kiến trúc (G3). Đề xuất kiểm ngay sau Story 2 (Task 2.6). Task 0.4 (từ điển 100% cho Story 0–2) đứng trước khi có bản tin. Đề xuất đổi thành "khung từ điển + test độ phủ", còn phần nội dung đi kèm từng task. Task 2.1 (NGSetup) không phụ thuộc RRC nên có thể đánh dấu [P].
7. **Thiếu task**: Task 0.0 (G2), Air + PDCP (G3), SimClock (G5), R-criterion, A1–A6/B1/B2, PDU Session Modification/Release (SPEC Story 3 có), Configuration Update Command, Mobility Registration Update (5.3 chỉ có Periodic), Registration Reject theo cause (SPEC Story 6), SUCI ECIES, IMS Registration 4G, đo đạc LTE.
8. Định dạng: ID không theo `[ID] [P] [Story]`; Story 0 lại dùng ID 0.5/0.6 trong "Giai đoạn 1", nên trùng tiền tố với hạ tầng.

**File cần sửa**: `TASKS.md`.
**Cách code**: mỗi task viết lại theo mẫu:
```
### [T2.2a] [Story 2] Nausf/Nudm 5G-AKA thành công
Phụ thuộc: T0.1 (Milenage/KDF), T2.1 (InitialUEMessage) — vì AMF chỉ gọi AUSF khi đã có SUCI từ InitialUEMessage
Nghiệm thu: RES* tính ở UE == XRES* ở AUSF với K/OPc = TS 35.208 TS1; trace có đúng 4 bản tin SBI theo thứ tự …; check_pcap(...) qua
Lệnh: pytest tests/test_t2_2a_aka.py -v   (kỳ vọng: 3 passed)
```
**⚠️ Bẫy bảo mật**: các nhánh lỗi (MAC failure, Synch failure) phải có test phủ định. UE **không** được tính RES* khi MAC sai.
**⚠️ Bẫy dữ liệu và lỗi**: kiểm AUTS: UDM khôi phục SQN_MS bằng f5* và f1* (TS 33.102 §6.3.5). Chạy lần hai phải không bị Synch failure ngoài ý muốn (G10).
**Cách test**: `& $T -G fields | Select-String "nr-rrc.rrcSetupRequest_element"`, mọi tên trường dùng trong TASKS phải tồn tại trong `tshark -G fields`.
**Xong là khi nào**: mọi task có phụ thuộc kèm lý do, tiêu chí bằng số, lệnh chạy được; mọi tên trường tshark đều tồn tại; có các task còn thiếu; không task nào đánh giá bằng tính từ.

---

### G10. SPEC

**Vấn đề**
* **Lẫn "cách làm"**: Python 3.12, Windows, `trace.pcapng`, `data/explanations_*.json`, `pytest`, `python run.py --scenario registration`, lệnh `tshark`, chọn mô hình TR 38.901 UMa, phông Times New Roman (yêu cầu UI thì giữ được, nhưng tên file và tên lệnh thì phải chuyển sang PLAN).
* **Story chưa theo mẫu**: không story nào có "Vì sao ưu tiên này", "Kiểm độc lập thế nào", hay kịch bản "Cho trước / khi / thì". Không có chỗ nào đánh dấu `[CẦN LÀM RÕ]`, trong khi có nhiều chỗ chưa rõ (SBI dùng HTTP/2 hay HTTP/1.1? NEA0 hay NEA2 khi học? SUCI dùng scheme nào?).
* **Tiêu chí lệch nhau**: SPEC §4 "Tốc độ thực thi Story 1 < 3 s … đến khi nhận Registration Complete" (Registration Complete thuộc Story 2); TASKS 2.5 "Story 1 + Story 2 < 3 s". Đo thật: import nguội `pycrate_asn1dir.RRCNR` mất **2.14 s**, `NGAP` **1.63 s**; import ấm 0.69 s mỗi module. Một gNB cần cả hai, nên lần chạy đầu khó đạt 3 s nếu tính "từ lúc bật hệ thống". Phải nói rõ đo từ mốc nào và ở trạng thái ấm hay nguội.
* **Tiêu chí không đo được**: "≥ 90% các trường chính" ("trường chính" chưa định nghĩa); "100% không treo" (chạy bao nhiêu lần, timeout bao lâu?); "reset sạch sẽ"; "ghi nhận timeout" (bao nhiêu giây?). "Milenage Test Sets 1–6" thì đo được, giữ nguyên.
* **Ca biên**:
  * 2 UE: có (§4) nhưng không có kịch bản cụ thể ở lớp RACH/ID.
  * UE lạ (SUPI không có trong UDM): **thiếu**. Cần nêu phản hồi của UDM/AUSF và cause của Registration Reject.
  * Chạy lần hai: có ("reset sạch") nhưng thiếu điều quan trọng nhất là **SQN**. UDM khởi động lại với SQN cũ trong khi USIM đã tăng SQN thì sẽ ra Synch failure. UE còn giữ 5G-GUTI của lần trước trong khi AMF mới không có ngữ cảnh thì sẽ ra Identity Request. Cần quy định lưu hay xóa ở đâu.
  * NF chết giữa chừng: có, nhưng không có số giây. Thiếu trường hợp collector chết và gNB chết khi UE đang CONNECTED.
  * Thiếu: bấm Next hai lần, bản tin đến sai trạng thái (ví dụ SMC Complete khi chưa gửi Command), UE ngoài vùng phủ của mọi cell.

**File cần sửa**: `SPEC.md`.
**Cách code**: chuyển phần "cách làm" sang PLAN. Viết lại mỗi story theo mẫu Story của skill (Vì sao ưu tiên / Kiểm độc lập / Kịch bản chấp nhận). Ví dụ:
> **Cho trước** UDM không có SUPI `imsi-001010000000099`, **khi** UE gửi Registration Request với SUCI tương ứng, **thì** trong ≤ 2 s đồng hồ ảo UE nhận Registration Reject cause #3 (hoặc giá trị đã chọn, có trích TS 24.501 §5.5.1.2.5) và trace có Nausf trả lỗi 404.

**⚠️ Bẫy bảo mật**: ca biên "UE lạ" cũng là ca bảo mật: AMF không được tiết lộ SUPI trong bản tin Reject.
**⚠️ Bẫy dữ liệu và lỗi**: SQN giữa các lần chạy (nêu trên).
**Cách test**: `Select-String SPEC.md -Pattern "\.py|\.json|pytest|tshark"` phải ra 0 dòng sau khi sửa; mỗi story có ít nhất 1 kịch bản Cho trước/khi/thì.
**Xong là khi nào**: SPEC chỉ còn "cái gì / vì sao"; mọi tiêu chí có số và mốc đo; đủ 4 ca biên người dùng yêu cầu, có thêm SQN và collector chết.

---

### G11. Thư mục git thứ hai

**Vấn đề**: `Emu5G/.git_admin/` là một git dir đầy đủ (`HEAD`, `config`, `index`, `objects/`), có remote cùng URL `hieuvu0212/Emulation5G`, log `23d8934 first commit`. Nó được giấu bằng `.gitignore` (`.git_admin/`). Yêu cầu là "không có thư mục git thứ hai". Repo chính `.git` vẫn đúng (mục 2.5).
**File cần sửa**: xóa `Emu5G/.git_admin/` và dòng `.git_admin/` trong `.gitignore`. Trước khi xóa, chạy `git --git-dir=.git_admin log --all --oneline` để chắc không có commit nào chưa có trong `.git`. Reviewer đã kiểm: chỉ có `23d8934`, commit này đã có trong `.git`.
**⚠️ Bẫy bảo mật**: hai git dir cùng remote thì một lệnh `push` chạy nhầm `--git-dir` có thể ghi đè lịch sử `main`.
**Cách test**: `Get-ChildItem -Force -Recurse -Directory -Filter "*.git*" D:\InternViettel\Emu5G | Select FullName` chỉ còn `.git`.
**Xong là khi nào**: chỉ còn một git dir; `git status` sạch.

---

## 4. Spot-check 10 bản tin (chọn ngẫu nhiên, `random.seed(20261031)` trên 138 dòng COVERAGE)

| Dòng | Bản tin / giao diện / giao thức (COVERAGE) | Kết quả | Nguồn |
|---|---|---|---|
| 11 | Msg3 RRCSetupRequest · Uu · UL-CCCH | **Đúng.** Có trong `UL-CCCH c1`; trường `ue-Identity` (randomValue 39 bit / ng-5G-S-TMSI-Part1), `establishmentCause`; mã hóa được 6 byte, Wireshark hiện `RRC Setup Request`; đứng sau RAR | TS 38.331 §6.2.2; Sườn §5.1.6 (bản LTE) |
| 19 | Identity Request · N1 · 5GMM | **Đúng tên, giao diện, vị trí** (sau Registration Request, trước Authentication). SPEC ghi "lấy SUCI/SUPI" là sai một nửa: UE không bao giờ gửi SUPI qua vô tuyến; identity type gồm SUCI, 5G-GUTI, IMEI, 5G-S-TMSI, IMEISV… | TS 24.501 §8.2.21, §9.11.3.3; TS 23.502 §4.2.2.2.2 |
| 54 | DL NAS Transport (PDU Session Establishment Accept) · N1 · "5GSM" | **Sai giao thức.** DL NAS Transport là 5GMM, chở 5GSM. Trên N2 bản tin này nằm trong `NAS-PDU` của PDUSessionResourceSetupRequest (dòng 53) | TS 24.501 §8.2.11, §8.3.2; TS 38.413 §9.2.1.1 |
| 57 | NGAP PDUSessionResourceSetupResponse · N2 | **Đúng.** Chở PDU Session Resource Setup Response Transfer có DL GTP tunnel của gNB, đúng như SPEC nói. Nhưng COVERAGE thiếu bước tiếp theo Nsmf_PDUSession_UpdateSMContext | TS 38.413 §9.2.1.2; TS 23.502 §4.3.2.2.1 bước 15 |
| 62 | PDU Session Release Request/Command/Complete · N1/N2/N4 | **Sai: gộp nhiều bản tin**, thiếu tên bản tin NGAP (PDUSessionResourceReleaseCommand/Response) và PFCP (Session Deletion) | TS 23.502 §4.3.4.2 |
| 64 | NGAP UEContextReleaseCommand · N2 | **Đúng** (AMF→gNB, sau UEContextReleaseRequest). Thiếu các bước SMF/UPF deactivate | TS 38.413 §8.3.3; TS 23.502 §4.2.6 |
| 79 | RRCReconfiguration (reconfigurationWithSync) · DL-DCCH | **Đúng.** `reconfigurationWithSync` nằm trong `SpCellConfig` (đã kiểm ASN.1: True). Target gNB dựng bản tin trong HandoverRequestAcknowledge, source gNB gửi, đúng như SPEC. Thiếu RRCReconfigurationComplete tới target | TS 38.331 §5.3.5.5.2; TS 38.300 §9.2.3.2 |
| 97 | LTE SIB2 · BCCH-DL-SCH | **Đúng.** SIB2 nằm trong `SystemInformation` (không đứng riêng); mã hóa được 25 byte, Wireshark hiện `SystemInformation [ SIB2 ]`; các trường SPEC kể (RACH, defaultPagingCycle, T300/T301/T310/N310) đều có | TS 36.331 §6.3.1; Sườn §4.3.3 |
| 122 | Downlink Data Notification / Ack · S11 · GTPv2-C | **Đúng** (SGW→MME, trước S1AP Paging) | TS 29.274 §7.2.11; TS 23.401 §5.3.4.3 |
| 132 | S1AP HandoverRequired / Command / Request / Notify | **Sai thứ tự và thiếu** HandoverRequestAcknowledge, eNB/MME StatusTransfer | TS 23.401 §5.5.1.2.2; TS 36.413 §8.4; Sườn §6.5 |

Tổng: **6/10 đúng** (11, 57, 64, 79, 97, 122; riêng 57, 64, 79 đúng bản tin nhưng COVERAGE thiếu bước kế cận), **1/10 đúng bản tin nhưng SPEC diễn giải sai** (19), **3/10 sai** (54, 62, 132).

## 5. Git

```
$ git status            -> On branch main / Your branch is up to date with 'origin/main'. / nothing to commit, working tree clean
$ git remote -v         -> origin https://github.com/hieuvu0212/Emulation5G.git (fetch) (push)
$ git branch -a         -> * main, remotes/origin/HEAD -> origin/main, remotes/origin/main
$ git ls-remote origin  -> 74f19d85b2189c3674d1379023285156367c53ee refs/heads/main  (== HEAD)
$ ls .git_admin         -> COMMIT_EDITMSG HEAD config description hooks index info logs objects refs   <- git dir thứ hai (G11)
```
Sau review: `git status --short` → `?? review/`. Reviewer **không** commit và không push. `review/.venv` và `review/out/*.pcapng` đã bị `.gitignore` bỏ qua.

---

## 6. Khối dán sang Antigravity

```text
REVIEW 1 (Claude) — ĐẶC TẢ & KẾ HOẠCH: CHƯA ĐẠT. KHÔNG viết mã nguồn tính năng cho tới khi sửa xong mục 1–5.
Chi tiết, số đo và cách tự kiểm: Emu5G/REVIEW_LOG.md mục "Review 1". Script đo: Emu5G/review/r1_*.py.
tshark ở D:\Tools\Wireshark\tshark.exe (4.6.9). venv: review\.venv (pycrate 0.8.1, cryptography 50.0.2).

1. PLAN §3 phải chạy lại thật, không được chép:
   - Milenage TS 35.208 Test Set 1: f1 đúng = 4a9ffac354dfafb3 (PLAN ghi 4a911c07d007a650 là SAI).
   - CryptoMobile KHÔNG cài được (PyPI không có, build cần MSVC) -> bỏ khỏi PLAN; tự cài Milenage/KDF/NAS security bằng cryptography.
   - Hex Test 3, 5, 6 bị Wireshark báo Malformed (NAS 7e0041010203 hỏng; NGSetupRequest thiếu SupportedTAList/DefaultPagingDRX).
     Test 7 là RegReq rỗng (reg type 0, No identity); Test 8 ngKSI=7; Test 9 PFCP "IE wrongly encoded"; Test 10 là Echo Request, không phải G-PDU có QFI.
   - Thêm requirements.txt ghim phiên bản; đưa script thử vào repo; mọi hex trong PLAN phải qua tshark: 0 malformed + đúng tên giao thức.
2. Thêm Task 0.0 (xếp đầu): dựng srsRAN Project (ZMQ) + srsUE + Open5GS trong WSL2 (máy chưa có WSL/Docker),
   bắt 4 pcap tham chiếu vào docs/ref/ (5G Registration, PDU Session, 4G Attach, VoLTE dedicated bearer), NEA0, PLMN 001/01, K/OPc = TS 35.208 TS1.
3. Kiến trúc (PLAN §1, §5):
   - Mỗi NF một IP loopback riêng (127.0.0.x); hiện gNB/UPF trùng UDP 2152, SMF/UPF 8805, MME/SGW/PGW 2123, 2 gNB trùng 38422 (Windows báo lỗi 10048).
   - Thêm tiến trình "Air" cho Uu: quảng bá MIB/SIB/Paging theo RSRP, gộp PRACH để có tranh chấp RACH khi 2 UE.
   - Thêm PDCP tối thiểu (COUNT, MAC-I NIA2, NEA2) để bảo mật AS là thật.
   - Schema trace: thêm run_id, ue, channel (dissector), kind (msg/state/calc/timer), l4 (ip:port, ppid), plain_hex; collector gán seq; NF chỉ phát khi gửi; decode_tree do collector tính từ raw_hex.
   - Bổ sung tiến trình PCF, PGW, PCRF, P-CSCF vào danh sách.
4. Đồng hồ ảo (SimClock) cho mọi timer 3GPP; chế độ từng bước phải dừng đồng hồ. Hiện tại pause > 6 s sẽ làm T3560/T3550 hết hạn.
5. pcapng (PLAN §2): Wireshark 4.6.9 KHÔNG có GSMTAP cho NR RRC (thử: NR MIB bị giải thành LTE MIB, vẫn 0 malformed).
   Dùng Exported PDU (linktype 252, tag 12 = "nr-rrc.bcch.bch"...). NGAP/S1AP: Eth+IPv4+SCTP DATA PPID 60/18, CRC32c little-endian.
   Tiêu chí mới thay cho "malformed=0": (a) _ws.malformed = 0, (b) không expert >= warning, (c) không gói nào rơi về "data", (d) frame.protocols và Info khớp danh sách mong đợi.
   Quyết định và ghi rõ: SBI xuất ra sao (HTTP/1.1 cổng 80 hay HTTP/2 + decode-as); NAS sau SMC hiện bản rõ thế nào.
6. COVERAGE: mỗi dòng đúng 1 bản tin (hiện 37/138 dòng gộp); thêm cột "Mục 3GPP" và "Dissector".
   Sửa: NR SIB2=chung+serving freq, SIB3=lân cận cùng tần, SIB4=khác tần NR, SIB5=E-UTRA (sửa cả SPEC Story 0);
   dòng 138 "RRCConnectionReestablishment" (không có "...Setup"); dòng 74 NAS là "service type = mobile terminated services" (mt-Access là cause RRC);
   dòng 54 DL NAS Transport là 5GMM; tách dòng 62/84/132; S1 HO thứ tự Required->Request->RequestAck->Command->StatusTransfer->Notify; ESM Information trước ULR.
   Thêm: LTE SIB6, SIB7, PSS/SSS LTE, dòng tính S và R; 4G Identity Req/Rsp, Auth Failure/Reject; Security Mode Reject;
   MeasurementReport A1,A2,A4,A5,A6,B1,B2 + measConfig/MeasurementReport LTE + Measurement Gap;
   Nsmf_PDUSession_UpdateSMContext; PFCP Session Deletion; RRCConnectionRelease, S1 UEContextReleaseRequest, Release Access Bearers;
   X2AP UEContextRelease; IMS REGISTER trên 4G; Activate Dedicated EPS Bearer Context Req/Accept; Rx AAR/AAA, Gx RAR/RAA; BYE + E-RAB Release; SUCI ECIES.
7. Thứ tự Story 2: ICS Request -> RRC SMC -> UECapabilityEnquiry/Information -> RRCReconfiguration (chở Registration Accept) -> Complete
   -> ICS Response -> UERadioCapabilityInfoIndication (TS 38.331 §5.6.1.1: lấy năng lực UE SAU khi bật bảo mật AS). Sửa lý do của Task 2.4.
8. Mô hình vô tuyến: hệ số NLOS = 39.08 (TR 38.901 Bảng 7.4.1-1), không phải 39.03. Với công thức của PLAN, RSRP(50 m) = -78.8 dBm,
   RSRP(1000 m) = -127.9 dBm, không phải -70/-110 -> sửa con số + dung sai. Định nghĩa LOS/NLOS, seed, N0, RSRQ; SINR cộng ở mW.
   Thêm task R-criterion và A1/A2/A4/A5/A6/B1/B2.
9. TASKS:
   - Lệnh Task 1.1 sai: "nr-rrc.rrcSetupRequest" không phải trường hợp lệ (tshark exit 4); dùng nr-rrc.rrcSetupRequest_element.
     Mọi tên trường phải có trong `tshark -G fields`.
   - Task 6.2: "phát lại tối đa 4 lần" chỉ đúng cho T3550/T3560; T3510 theo attempt counter 5; T3512 là chu kỳ; T3517 hết hạn thì hủy.
   - TS 33.501 Annex A KHÔNG có vector số cho KDF -> ghi nguồn vector khác; thêm test SUCI theo TS 33.501 Annex C.4.
   - Tách task to: 0.3, 2.2, 2.5, 6.2, 7.2, 7.3, 8.2. Kiểm 2 UE / NF chết / chạy lần hai ngay sau Story 2, không để cuối.
   - Thay mọi tiêu chí kiểu "mượt mà", "chính xác", "đầy đủ", "≈" bằng số đo + lệnh. Dùng định dạng [ID] [P] [Story].
   - Thêm task: 0.0 (trace thật), Air+PDCP, SimClock, R-criterion, các sự kiện đo, PDU Session Mod/Release, Config Update,
     Mobility Registration Update, Registration Reject theo cause, SUCI ECIES, IMS Registration 4G, đo đạc LTE.
10. SPEC: bỏ tên file, tên lệnh, phiên bản Python, pytest, tshark (chuyển sang PLAN). Viết mỗi story có "Vì sao ưu tiên",
    "Kiểm độc lập", "Cho trước/khi/thì". Đánh dấu [CẦN LÀM RÕ] cho: SBI HTTP/2 hay 1.1, NEA0 hay NEA2 khi học, SUCI scheme.
    Tiêu chí 3 s: ghi rõ đo từ mốc nào, kho .pyc ấm hay nguội (import nguội RRCNR 2.14 s + NGAP 1.63 s).
    Thêm ca biên: UE lạ (SUPI không có trong UDM), SQN và 5G-GUTI khi chạy lần hai, collector chết, bấm Next hai lần, bản tin sai trạng thái.
11. Xóa thư mục git thứ hai Emu5G/.git_admin và dòng ".git_admin/" trong .gitignore (đã kiểm: commit duy nhất 23d8934 đã có trong .git).

Khi sửa xong: cập nhật trạng thái trong README, tạo REVIEW_REQUEST.md có output đo thật dán nguyên văn, rồi dừng chờ Review 2.
```


---
---

# Review 2: Đặc tả và kế hoạch (sau khi sửa theo Review 1)

Ngày: 2026-10-31. Trạng thái repo được review: chưa commit (`git status`: 6 file sửa, 5 mục mới chưa track), `HEAD` = `origin/main` = `74f19d8`.
Đầu vào: `REVIEW_REQUEST.md`, các file SPEC/PLAN/TASKS/COVERAGE/README đã sửa, `tools/feasibility/run_all.py`, `tools/coverage_lint.py`, `requirements.txt`.

## Kết luận: **CHƯA ĐẠT**, nhưng đã tiến bộ rõ

Khoảng 2/3 yêu cầu của Review 1 đã được sửa đúng và **kiểm lại được** (mục 2). Vẫn chưa được viết code tính năng vì 3 lý do chặn:

1. **Công cụ tự kiểm vẫn báo "xanh" khi dữ liệu sai.** Tôi đổi tag dissector của MIB thành một tên không tồn tại: frame 1 không giải mã được gì, nhưng `run_all.py` vẫn in "TOÀN BỘ KIỂM THỬ KHẢ THI ĐẠT 100%!". Lý do: tiêu chí thứ 4 (tên giao thức/Info khớp danh sách) **không được cài**. Thêm nữa, phần KDF in `[OK ]` mà không so với giá trị nào, và docstring của `coverage_lint.py` ghi "kiểm tên RRC theo pycrate" nhưng code không làm việc đó.
2. **Cột "Frame tham chiếu" trong COVERAGE là số bịa.** Cả 285/285 dòng trỏ vào 4 file pcap **chưa tồn tại** (`docs/ref/` không có). Có những "frame" không thể có trong pcap: PSS/SSS/PBCH, sự kiện tính S/R, tính ECIES. 55 dòng có số frame trùng đúng với STT.
3. **Con số nghiệm thu RSRP sai.** PLAN §4.1 đổi tần số sang `fc = 3.5 GHz` nhưng vẫn giữ −78.8/−127.9 dBm. Chính phép cộng PLAN viết ra, `13.54 + 68.087 + 10.881`, cho **92.51** chứ không phải 89.8. Một phần lỗi do reviewer: xem đính chính ở R2-3.

---

## 1. Lệnh chạy lại (PowerShell, đứng ở `D:\InternViettel\Emu5G`)

```powershell
$env:PYTHONIOENCODING="utf-8"; $P="review\.venv\Scripts\python.exe"; $T="D:\Tools\Wireshark\tshark.exe"
& $P tools\feasibility\run_all.py            # của Antigravity: exit 0, output trùng REVIEW_REQUEST
& $P tools\coverage_lint.py                  # của Antigravity: exit 0
& $P review\r2_dissector_names.py            # tên dissector nào Wireshark 4.6.9 thật sự có
& $P review\r2_plan_checks.py                # chạy nguyên văn khối mã PLAN, tính lại RSRP, bind cổng 80
& $P review\r2_coverage_check.py             # 285 dòng, frame tham chiếu, mục 3GPP gán trùng
```
Phép thử phá (mutation test) cho `run_all.py`: chép script sang thư mục tạm, đổi `exported_pdu("nr-rrc.bcch.bch"` thành `exported_pdu("lte_rrc.bcch.bch"` rồi chạy (mục R2-1).

---

## 2. Đã đo và xác nhận đúng

| Mục Review 1 | Đo lại | Kết quả |
|---|---|---|
| G1: hex hỏng trong PLAN | `grep -cE "7e0041010203\|4a911c07d007a650\|30010000aabbccdd\|00150026000003001b" PLAN.md` | **0**: hex hỏng và f1 sai đã bị gỡ |
| G1: chạy lại được | `run_all.py` | exit 0, 4.3 s; phần PHẦN 1→"ĐẠT 100%" **trùng từng dòng** với REVIEW_REQUEST §2.1 (đã `diff`) |
| G1: Milenage | đọc `run_all.py` dòng 266–273 | 8 `assert` thật với giá trị TS 35.208 Test Set 1 |
| G3: cổng | `r2_plan_checks.py` (3) | bind `127.0.0.4:80`, `127.0.0.5:80`, `127.0.0.8:80` OK khi không có quyền admin; bảng IP không còn trùng |
| G4: dòng gộp | `r2_coverage_check.py` (a) | 285 dòng, STT liên tục 1..285. Không còn "/". 13 dòng có "và/+/," đều là mô tả trường trong ngoặc, không phải gộp bản tin |
| G4: tên sai | đọc dòng 6–9, 108, 283 | NR SIB2–5 đúng theo ASN.1; `RRCConnectionReestablishment` đúng; Service Request mang `service type = mobile terminated services` |
| G4: bản tin thiếu | `r2_coverage_check.py` (c) | Có đủ: LTE SIB1–7 (158–165), PSS/SSS LTE, S/R LTE, A1–A6/B1/B2 (111–118), MeasurementReport LTE, Measurement Gap, IMS REGISTER/401 (cả 5G và 4G), Activate Dedicated EPS Bearer, Rx AAR, Gx RAR, UECapabilityInfoIndication, UERadioCapabilityInfoIndication, Nsmf UpdateSMContext, PFCP Deletion, RRCConnectionRelease, Release Access Bearers, X2AP UEContextRelease, HandoverNotify, SUCI ECIES, Security Mode Reject |
| G6: Exported PDU | `r2_dissector_names.py` | 7/7 tên `nr-rrc.*` mà PLAN dùng đều được Wireshark nhận |
| G7: thứ tự | SPEC S2.1, TASKS T2.4→T2.5a, COVERAGE 41–46 | AS SMC đứng **trước** UECapabilityEnquiry; ESM Information trước ULR (T7.2b); S1 HO đúng thứ tự Required→Request→RequestAck→Command→StatusTransfer→Notify (T7.4, COVERAGE 242–248) |
| G8: công thức | PLAN §4.1, §4.3 | 39.08 ✔; d'BP = 4·24·0.5·3.5e9/3e8 = 560 m ✔; công thức LOS sau điểm gãy đúng TR 38.901; N0_RE = −174 + 44.77 + 7 = −122.23 dBm ✔; P_tx_RE = 10.84 dBm ✔; SINR cộng ở mW ✔ |
| G9: tên trường tshark | so mọi `nr-rrc.*_element` trong TASKS với `tshark -G fields` (269 374 trường) | 4/4 tồn tại, kể cả `nr-rrc.rrcSetupRequest_element` (lỗi cũ của T1.1 đã sửa) |
| G9: timer | TASKS T6.2a | T3550/T3560 4 lần phát lại; T3510 theo attempt counter 5; T3512 là chu kỳ; T3517 hết hạn thì hủy |
| G9: tách task | TASKS | 0.3a/b, 2.2a/b/c, 2.5a/b, 3.2a/b, 5.1a/b, 6.1a/b, 6.2a/b, 7.2a/b, 7.3a/b; kiểm ca biên dời lên T2.6 |
| G10: mẫu story | SPEC §4 | Mọi story có "Vì sao ưu tiên", "Kiểm độc lập", Cho trước/Khi/Thì; có 6 nhóm ca biên (2 UE, UE lạ, chạy lần hai và SQN, NF chết, collector chết, Next hai lần, UE ngoài vùng phủ) |
| G10: A3 | SPEC S5.1 | Off 2 dB + Hys 1 dB ⇒ ngưỡng 3 dB, TTT 100 ms (giá trị có trong ENUM TimeToTrigger) ✔ |
| G11: git | `find D:\InternViettel -maxdepth 4 -name ".git*"` | Chỉ còn `Emu5G/.git`; remote đúng; không có commit hay push mới |

---

## 3. Phải sửa (xếp theo mức nguy hiểm)

| # | Mức | Vấn đề | Tự kiểm lại bằng |
|---|---|---|---|
| R2-1 | **Chặn** | Kiểm tra tự động báo xanh giả: tiêu chí (d) chưa cài; KDF in `[OK]` mà không so; `coverage_lint.py` không kiểm điều docstring hứa | phép thử phá ở mục 1 → vẫn "ĐẠT 100%" |
| R2-2 | **Chặn** | Cột "Frame tham chiếu" bịa cho 285/285 dòng | `Test-Path docs\ref` → False; `r2_coverage_check.py` (b) |
| R2-3 | **Chặn** | RSRP −78.8/−127.9 sai sau khi đổi fc = 3.5 GHz; phép cộng trong PLAN sai; khoảng nghiệm thu T0.5 sẽ làm code đúng bị FAIL | `r2_plan_checks.py` (2) |
| R2-4 | Cao | 30 dòng COVERAGE và PLAN §2.2 dùng `lte_rrc.*`, tên này **không tồn tại**; `http:json`/`calc`/`exported_pdu:*` không phải dissector; `mac-nr`/`mac-lte` qua Exported PDU rơi về `data`; Msg1 không phải MAC PDU | `r2_dissector_names.py` |
| R2-5 | Cao | SimClock chỉ là đối tượng trong một tiến trình, không có giao thức cho NF ở tiến trình khác; khối `TraceEvent` trong PLAN không chạy (TypeError) | `r2_plan_checks.py` (1), (4) |
| R2-6 | Cao | Khóa AS sai: `K_RRCint = KDF(K_gNB, 0x02, 0x02)` dùng nhầm bộ phân biệt của NAS | TS 33.501 Bảng A.8-1 |
| R2-7 | Cao | Task 0.0: stack srsUE + Open5GS không có IMS nên không bắt được `ref_4g_volte`; T0.0 chặn T0.1/T0.2a/T0.3a/T0.4/T7.1 trong khi máy chưa có WSL | đọc TASKS T0.1 "Phụ thuộc: T0.0" |
| R2-8 | Trung bình | SBI sai phương thức HTTP (UDM `generate-auth-data` là POST, `5g-aka-confirmation` là PUT); "đúng 4 bản tin SBI" sai số; `TraceEvent.proto` vẫn ghi `http2` | TS 29.503, TS 29.509 |
| R2-9 | Trung bình | Air lọc quảng bá theo Q_rxlevmin, nên UE ở −128 dBm không nhận được SIB1 và không tính được S, trái với SPEC S0.2 và T0.6 | PLAN §1.3 mục 1 vs SPEC S0.2 |
| R2-10 | Trung bình | Ca biên "UE lạ: trace không lộ SUPI" không thể đạt với SUCI null-scheme mặc định | SPEC §3.4 vs T2.6 ca 2 |
| R2-11 | Trung bình | Bảng IP thiếu MME#2 (S10 TAU), eNB#2 (X2/S1 HO), S-CSCF (IMS-AKA 401), N26 (EPS Fallback HO) | `grep -E "MME#2\|eNB#2\|S-CSCF\|N26" PLAN.md` → 0 |
| R2-12 | Trung bình | 8 dòng COVERAGE có mục 3GPP mâu thuẫn (một mục gán cho 2 bản tin khác nhau) | `r2_coverage_check.py` (d) |
| R2-13 | Trung bình | Số liệu và thứ tự lệch giữa các file (N310/T310, timeout NF, cause UE lạ, T4.1, COVERAGE 50/51, S6.2) | bảng R2-13 |
| R2-14 | Thấp | TASKS vẫn dùng tính từ mơ hồ ở 22 chỗ trong phần nghiệm thu; T0.3a nghiệm thu bằng file của feasibility | awk ở R2-14 |
| R2-15 | Thấp | `requirements.txt` còn 4 gói không ghim; SPEC vẫn có chi tiết triển khai; README tuyên bố ECIES/KDF "đã triển khai"; `D:\git_admin_trash` còn là git dir cùng remote | R2-15 |

---

### R2-1. Kiểm tra tự động báo xanh giả

**Vấn đề (đã đo)**
* Phép thử phá: đổi tag dissector của MIB thành `lte_rrc.bcch.bch`. Output:
  ```
  [OK ] tshark _ws.malformed: 0 gói (PASS)
  [OK ] tshark expert severity >= warning: 0 cảnh báo (PASS)
  [OK ] tshark data fallback: 0 gói (PASS)
    1	exported_pdu	                <- không giải mã được gì
  TOÀN BỘ KIỂM THỬ KHẢ THI (FEASIBILITY) ĐẠT 100%!
  ```
  `run_all.py` dòng 476–480 chỉ **in** danh sách giao thức, không so với danh sách mong đợi. Vậy mà PLAN §2.3, README và REVIEW_REQUEST đều nói "thỏa mãn đồng thời 4 điều kiện".
* Điều kiện 3 (`data && !gtp && !icmp && !http`) không bắt được trường hợp này. Frame có tên dissector lạ không có lớp `data` nào cả, chỉ có `exported_pdu`.
* `run_all.py` dòng 306 in `[OK ] Chuỗi phái sinh 5G KDF (TS 33.501 Annex A)` mà không có `assert` nào cho 7 khóa. Chữ `[OK ]` ở đây là khẳng định không có cơ sở.
* `coverage_lint.py` docstring quy tắc 3: "tên bản tin cơ sở phải tồn tại trong định nghĩa ASN.1 của pycrate". Code (dòng 37–58) chỉ đếm cột và tìm "/".

**File cần sửa**

| Thứ tự | File | Việc | Mới/sửa |
|---|---|---|---|
| 1 | `tools/feasibility/run_all.py` | Thêm `EXPECTED = [(protocols_suffix, info_substring), …]` cho 11 frame; `assert` từng frame; thêm điều kiện "frame.protocols không bao giờ bằng đúng `exported_pdu`" | sửa |
| 2 | `tools/feasibility/run_all.py` | KDF: ghi rõ "chưa có vector chuẩn" (in `[INFO]`, không in `[OK]`), hoặc so với giá trị lấy từ trace Open5GS sau T0.0 | sửa |
| 3 | `tools/coverage_lint.py` | Cài quy tắc 3; thêm quy tắc "cột dissector phải nằm trong danh sách tên Wireshark có thật"; thêm quy tắc "frame tham chiếu trỏ tới file tồn tại" (R2-2) | sửa |
| 4 | PLAN §2.3, README | Thêm điều kiện 5: không frame nào chỉ có `exported_pdu` | sửa |

**Cách code**
```python
EXPECTED: list[tuple[str, str]]   # [("exported_pdu:nr-rrc", "MIB"), ("exported_pdu:nr-rrc", "SIB1"), ...] theo đúng thứ tự frame
def check_frames(pcap: Path, expected: list[tuple[str, str]]) -> None
    # tshark -T fields -e frame.protocols -e _ws.col.Info; assert len bằng nhau; với từng frame:
    # protocols.endswith(exp_proto) và exp_info in info; assert protocols != "exported_pdu"
def known_dissectors() -> set[str]
    # một nguồn duy nhất: danh sách đã kiểm bằng review/r2_dissector_names.py (hoặc sinh động bằng cách đó)
```
Cách đã LOẠI BỎ: dựa vào `data && !…` để phát hiện frame không giải mã. Phép thử phá cho thấy frame có tên dissector lạ không có lớp `data`.

**⚠️ Bẫy bảo mật**: không có.
**⚠️ Bẫy dữ liệu và lỗi**: so `_ws.col.Info` bằng "chứa chuỗi", vì Wireshark có thể thêm khoảng trắng hoặc ngoặc (ví dụ `SIB1 ` có dấu cách cuối).

**Cách test**: lặp lại phép thử phá ở mục 1 thì `run_all.py` phải **exit ≠ 0** và chỉ ra frame 1. Đổi một tên dissector trong COVERAGE thành `lte_rrc.ul.dcch` thì `coverage_lint.py` phải exit 1.
**Xong là khi nào**: cả hai phép thử phá đều FAIL đúng chỗ; không còn `[OK]` nào không có `assert` đi kèm.

---

### R2-2. Cột "Frame tham chiếu" bịa

**Vấn đề (đã đo)**: `r2_coverage_check.py` (b):
```
file được trỏ tới: {'ref_5g_registration.pcapng': 114, 'ref_5g_pdu_session.pcapng': 35, 'ref_4g_volte.pcapng': 38, 'ref_4g_attach.pcapng': 98}
docs/ref tồn tại: False
STT   1 PSS ... PHY Event -> ref_5g_registration.pcapng#1        STT  11 Sự kiện tính S ... Math Event -> ...#11
STT  54 SUCI ECIES ... Crypto Event -> ...#54                    STT 155 LTE PSS ... -> ref_4g_attach.pcapng#1
số frame trùng đúng STT: 55 / 285
```
* PSS/SSS/PBCH là tín hiệu vật lý; trace của srsRAN không có frame cho chúng. Sự kiện tính S/R và ECIES là tính toán nội bộ, không phải gói tin.
* TAU, Detach, X2/S1 HO, RLF (dòng 210–285) trỏ vào `ref_4g_attach.pcapng#56..98`, trong khi một trace Attach không chứa các thủ tục đó.
* Đây là dữ liệu trông như đã kiểm nhưng thực ra không ai kiểm, đúng loại ✅ sai mà checklist nghiệm thu cảnh báo.

**File cần sửa**: `COVERAGE.md` (cột 7): ghi `chưa có (chờ T0.0)` cho đến khi file tồn tại thật. Dòng nào không thể có trong pcap (PHY, calc, crypto) thì ghi `không áp dụng — kiểm bằng <tên test>`. Thêm file `ref_4g_mobility.pcapng` (TAU/Detach/HO/RLF) nếu muốn có tham chiếu cho nhóm đó.
**Cách code**: `coverage_lint.py` kiểm: nếu cột 7 có dạng `file#n` thì file phải tồn tại và `tshark -r file -Y frame.number==n` phải ra đúng 1 dòng có tên bản tin khớp cột 2.
**⚠️ Bẫy bảo mật**: không có.
**⚠️ Bẫy dữ liệu và lỗi**: số frame trong trace thật chỉ biết được sau khi bắt; không được điền trước.
**Cách test**: `& $P tools\coverage_lint.py` exit 0 khi `docs/ref/` chưa có và mọi dòng ghi `chưa có`; exit 1 nếu còn dòng `file#n` trỏ vào file không tồn tại.
**Xong là khi nào**: 0 dòng trỏ tới file không tồn tại.

---

### R2-3. Con số RSRP sai (có phần lỗi của reviewer)

**Vấn đề (đã đo, `r2_plan_checks.py` (2))**
```
fc=3.5 GHz  d2D=  50 m: 20log10(fc)=10.881  PL_NLOS'= 92.51 dB  RSRP= -81.66 dBm
fc=3.5 GHz  d2D=1000 m: 20log10(fc)=10.881  PL_NLOS'=141.67 dB  RSRP=-130.82 dBm
fc=2.55 GHz d2D=  50 m:  20log10(fc)=8.131  PL_NLOS'= 89.76 dB  RSRP= -78.91 dBm
fc=2.55 GHz d2D=1000 m:  20log10(fc)=8.131  PL_NLOS'=138.92 dB  RSRP=-128.07 dBm
PLAN ghi: PL(50)=13.54+68.087+10.881 = 89.8 ; PL(1000)=13.54+117.245+10.881 = 138.9   -> cộng lại đúng: 92.508 141.666
```
* PLAN §4.1 dùng fc = 3.5 GHz, nhưng PLAN §4.2, SPEC S0.1/S0.2 và TASKS T0.5 vẫn dùng con số của 2.55 GHz.
* **Đính chính của reviewer**: con số −127.9 dBm trong Review 1 (G8, phần "Cách test") do tôi tính bằng hệ số 39.03, nên sai. Ở 2.55 GHz với hệ số 39.08, giá trị đúng là −128.07 dBm. Khoảng nghiệm thu T0.5 `[−128.0, −127.8]` là chép từ con số sai của tôi. Một mô hình cài đúng sẽ FAIL test đó. Tôi đã ghi đính chính ngay tại Review 1.
* Cũng chưa có cấu hình cell nào nói băng tần là gì (bảng `radio_config.yaml` của PLAN cũ đã bị xóa). Trong khi đó feasibility mã hóa SIB1 với `freqBandIndicatorNR = 41`, mà n41 không chứa 3.5 GHz (n41 là 2496–2690 MHz).

**File cần sửa**: PLAN §4.1–4.2 (chọn **một** băng: n41/2.55 GHz cho khớp SIB1, hoặc n78/3.5 GHz và sửa SIB1 sang `freqBandIndicatorNR = 78`); SPEC S0.1/S0.2 (Srxlev: với n78 là 38.34 dB và −10.82 dB, với n41 là 41.09 dB và −8.07 dB); TASKS T0.5 (khoảng ±0.1 quanh con số mới); thêm lại bảng cấu hình cell (band, ARFCN, PCI, vị trí).
**Cách code**: con số trong tài liệu phải **sinh từ code**. `tools/feasibility/radio_numbers.py` in ra 4 giá trị; PLAN dán nguyên văn output đó.
**⚠️ Bẫy dữ liệu và lỗi**: một nguồn duy nhất cho `fc`. Nếu `fc` nằm trong YAML thì test đọc YAML, không viết cứng 3.5.
**Cách test**: `& $P tools\feasibility\radio_numbers.py` ra đúng con số trong PLAN/SPEC/TASKS (±0.01).
**Xong là khi nào**: 3 file dùng cùng một băng và cùng con số; SIB1 khớp băng đó.

---

### R2-4. Tên dissector không tồn tại và MAC chưa có cách đóng gói

**Vấn đề (đã đo, `r2_dissector_names.py`, Wireshark 4.6.9)**
```
lte_rrc.bcch.bch / .bcch.dl.sch / .dl.ccch / .ul.ccch / .dl.dcch / .ul.dcch  -> exported_pdu   KHÔNG TỒN TẠI
lte-rrc.bcch.bch / .bcch.dl.sch / .dl.ccch / .ul.ccch / .dl.dcch / .ul.dcch / .pcch -> exported_pdu:lte_rrc  CÓ
http / http:json / calc / exported_pdu:nr-rrc / exported_pdu:lte_rrc         -> exported_pdu   KHÔNG TỒN TẠI
mac-nr, mac-lte (payload không có ngữ cảnh)                                   -> exported_pdu:data
```
* COVERAGE: 30 dòng `lte_rrc.*` (8 ul.dcch, 8 dl.dcch, 7 bcch.dl.sch, 4 dl.ccch, 2 ul.ccch, 1 bcch.bch). PLAN §2.2 cũng ghi `lte_rrc.bcch.dl.sch\0`. Chính `run_all.py` dòng 428 lại dùng `lte-rrc.bcch.dl.sch` (gạch ngang, đúng). Tức là bảng "nguồn duy nhất" mâu thuẫn với script.
* `mac-nr`/`mac-lte` cần thông tin ngữ cảnh (RNTI type, direction…). Không có thì rơi về `data`, vi phạm điều kiện 3. PLAN §2.2 không có dòng nào cho MAC. Msg1 (PRACH preamble) là tín hiệu vật lý, không có MAC PDU, nên không thể là `mac-nr`.

**File cần sửa**: PLAN §2.2 (đổi sang `lte-rrc.*`; thêm dòng MAC); COVERAGE cột 5.
**Cách code**: MAC-NR/MAC-LTE dùng framing UDP của Wireshark (heuristic `mac_nr_udp`/`mac_lte_udp`: chuỗi `"mac-nr"`/`"mac-lte"` + các tag ngữ cảnh RNTI type, direction, RNTI rồi tag payload). Phải thử bằng một pcap nhỏ như mục 2.3 của Review 1 trước khi ghi vào PLAN. Msg1: `kind="calc"` hoặc `"phy"` trong trace, **không** ghi pcap. Cột 5 của COVERAGE ghi `không có trong pcap`.
**⚠️ Bẫy dữ liệu và lỗi**: tên dissector RRC LTE dùng gạch ngang `lte-rrc.`, trong khi tên **trường** lọc dùng gạch dưới `lte_rrc.` (ví dụ `lte_rrc.rrcConnectionRequest_element`). Hai thứ khác nhau.
**Cách test**: `& $P review\r2_dissector_names.py` với mọi giá trị cột 5 → không giá trị nào ra `KHÔNG TỒN TẠI`; pcap MAC RAR thử nghiệm ra `mac-nr` có Info "RAR", 0 data.
**Xong là khi nào**: mọi tên trong PLAN §2.2 và COVERAGE cột 5 đều có thật; MAC có cách đóng gói đã chạy thử.

---

### R2-5. SimClock không qua được ranh giới tiến trình; khối TraceEvent không chạy

**Vấn đề (đã đo, `r2_plan_checks.py`)**
```
(1) Chạy nguyên văn khối TraceEvent của PLAN §5:  LỖI: TypeError non-default argument 'run_id' follows default argument
(4) pause rồi advance 10 s -> now = 0 fired = []      resume rồi advance 10 s -> now = 10000 fired = [('T3560', 6000)]
```
* Thuật toán SimClock đúng **trong một tiến trình**. Nhưng PLAN §1.1 nói mỗi NF là một tiến trình riêng, mà `call_at(t, callback)` nhận một hàm Python, không gửi qua socket được. PLAN không nói: ai giữ đồng hồ gốc; NF nhận "tick" thế nào; `advance_by` được gọi bởi ai và theo nhịp nào khi chạy bình thường; `ts_sim_ms` của hai tiến trình khớp nhau ra sao.
* PLAN §6.2 bước 3: "NF chờ tín hiệu từ WebSocket", nhưng §5 chỉ có kênh NF → collector một chiều qua TCP 9999. NF không phải WebSocket client.
* Trong `SimClock`, `_cond` được khai báo nhưng không dùng.

**File cần sửa**: PLAN §5, §6.2, §8.
**Cách code**
```
Collector (đồng hồ gốc) ──TICK{t_ms}──▶ mọi NF   (cùng kết nối TCP 9999, thành hai chiều)
NF ──SEND_REQ{seq_hint}──▶ Collector; khi đang ở chế độ bước, Collector chỉ trả GRANT khi người học bấm Next
class LocalClock:                      # mỗi NF một bản, chỉ tiến khi nhận TICK
    def on_tick(self, t_ms: int) -> None       # chạy các timer có hạn <= t_ms theo thứ tự
    def call_at(self, t_ms: int, cb) -> TimerHandle
async def gate_send(ev: TraceEvent) -> None    # NF gọi trước khi gửi bản tin thật; chờ GRANT khi đang bước
```
Hợp đồng: chỉ collector phát TICK; NF không tự tăng giờ. `@dataclass` phải để mọi trường có giá trị mặc định ở cuối (`schema_version: int = 1` đặt sau cùng) hoặc dùng `kw_only=True`.
Cách đã LOẠI BỎ: mỗi NF dùng `time.monotonic()` rồi trừ đi thời gian pause. Mỗi tiến trình sẽ lệch một ít, sau vài lần pause thì timer giữa UE và AMF không còn cùng mốc.
**⚠️ Bẫy bảo mật**: chỉ nhận `GRANT`/`TICK` từ `127.0.0.100`.
**⚠️ Bẫy dữ liệu và lỗi**: nếu collector chết thì NF phải tự chuyển sang tick theo đồng hồ thật, có ghi log, không được đứng im mãi (ca biên SPEC §5.4).
**Cách test**: 2 tiến trình (giả AMF + giả UE) cùng đặt timer 6 s; pause 30 s đồng hồ thật; resume. Cả hai timer nổ ở cùng `ts_sim_ms = 6000`. Khối mã trong PLAN chạy được bằng `exec` (như `r2_plan_checks.py`).
**Xong là khi nào**: PLAN mô tả đủ giao thức TICK/GRANT; mọi khối mã Python trong PLAN chạy được.

---

### R2-6. Dẫn xuất khóa AS sai

**Vấn đề**: PLAN §1.4 ghi `K_RRCint = KDF(K_gNB, 0x02, 0x02)` và `K_RRCenc = KDF(K_gNB, 0x02, 0x01)`. Theo TS 33.501 Annex A.8 (Bảng A.8-1), bộ phân biệt loại thuật toán là: N-NAS-enc 0x01, N-NAS-int 0x02, **N-RRC-enc 0x03, N-RRC-int 0x04**, N-UP-enc 0x05, N-UP-int 0x06. FC = 0x69, P1 = mã thuật toán (NIA2/NEA2 = 0x02). PLAN đang dùng bộ phân biệt của **NAS-int** cho RRC-int, còn K_RRCenc thì đặt NEA2 (0x02) vào chỗ bộ phân biệt.
**File cần sửa**: PLAN §1.4; TASKS T0.2c, T2.4.
**Cách code**: `K_RRCint = KDF(K_gNB, 0x69, b'\x04', b'\x02')[-16:]`, `K_RRCenc = KDF(K_gNB, 0x69, b'\x03', b'\x02')[-16:]`; tương tự K_UPenc 0x05, K_UPint 0x06. Ghi rõ đầu vào của NIA2/NEA2: COUNT 32 bit, BEARER = SRB id − 1 (TS 38.323 §5.9), DIRECTION (0 UL, 1 DL), độ dài.
**⚠️ Bẫy bảo mật**: dùng nhầm bộ phân biệt thì khóa RRC trùng vai trò với khóa NAS; tách lớp khóa không còn.
**⚠️ Bẫy dữ liệu và lỗi**: cùng một `kdf()` cho mọi tầng. Sai FC hay P0 vẫn ra 32 byte "trông hợp lệ", không có lỗi nào báo, nên chỉ test đối chiếu mới bắt được.
**Cách test**: so K_RRCint/K_RRCenc với giá trị trong trace Open5GS/srsRAN (log của srsRAN in khóa ở mức debug) sau T0.0; trước đó thì test "K_RRCint ≠ K_NASint với cùng đầu vào".
**Xong là khi nào**: PLAN có đúng bảng A.8-1; test đối chiếu có mặt trong T0.2c.

---

### R2-7. Task 0.0: VoLTE không bắt được bằng stack đã nêu; T0.0 chặn cả dự án

**Vấn đề**
* srsUE không có SIP/IMS client, và Open5GS không gồm IMS core (P-CSCF/S-CSCF). Vậy `docs/ref/ref_4g_volte.pcapng` (IMS REGISTER/401, INVITE, bearer QCI 1) **không thể** bắt bằng "Open5GS + srsRAN + srsUE" như PLAN §7 ghi. Cần thêm IMS core (ví dụ Kamailio làm P/S/I-CSCF, kèm HSS hỗ trợ Cx), PCRF có Rx, và một SIP client chạy trên TUN của srsUE.
* Máy hiện chưa có WSL/Docker (Review 1, mục 1.1). Cài WSL2 cần quyền admin và có thể cần khởi động lại. Thế mà T0.1 (Milenage, đã chứng minh chạy được không cần trace), T0.2a, T0.3a, T0.4, T7.1 đều "phụ thuộc T0.0". T0.1 còn mang nhãn `[P]` trong khi phụ thuộc T0.0.
* PLAN §7 không ghi phiên bản Open5GS/srsRAN (Review 1 G2 có yêu cầu).

**File cần sửa**: TASKS T0.0 (tách T0.0a 5G Registration + PDU Session; T0.0b 4G Attach; T0.0c VoLTE kèm IMS core), bỏ phụ thuộc T0.0 khỏi T0.1/T0.2a/T0.3a/T0.4/T7.1; chỉ các task "so với trace thật" mới phụ thuộc T0.0x. PLAN §7 ghi phiên bản cụ thể và thành phần IMS.
**⚠️ Bẫy bảo mật**: IMS core và WebUI Open5GS có tài khoản mặc định; chỉ bind trong WSL, không mở ra LAN.
**⚠️ Bẫy dữ liệu và lỗi**: IMS-AKA dùng khóa từ HSS của IMS; nếu khác K/OPc của EPS thì RES không khớp. Ghi rõ cấu hình thuê bao IMS.
**Cách test**: `tshark -r docs/ref/ref_4g_volte.pcapng -Y "sip.Method == \"REGISTER\""` ra ≥ 2 dòng và `-Y "gtpv2.message_type == 95"` (Create Bearer Request) ra ≥ 1 dòng.
**Xong là khi nào**: T0.0 tách theo khả năng thực hiện; thứ tự task cho phép làm T0.1 → T0.2 → T0.3 ngay mà không cần WSL.

---

### R2-8 → R2-15. Các mục nhỏ hơn (mỗi mục: vấn đề → sửa → kiểm)

**R2-8 SBI** (TASKS T2.2a):
* `GET …/generate-auth-data` → phải là **POST** `/nudm-ueau/v1/{supiOrSuci}/security-information/generate-auth-data` (TS 29.503).
* `POST …/5g-aka-confirmation` → phải là **PUT** `/nausf-auth/v1/ue-authentications/{authCtxId}/5g-aka-confirmation` (TS 29.509).
* "Đúng 4 bản tin SBI" là sai: có 3 cặp yêu cầu/phản hồi = 6 bản tin HTTP, 8 nếu có Nudm_UEAuthentication_ResultConfirmation (`POST /{supi}/auth-events`).
* PLAN §5 `proto: … http2` → đổi thành `http` cho khớp quyết định HTTP/1.1.

Kiểm: `tshark -Y "http.request.method == \"PUT\""` có đúng 1 dòng trong trace Story 2.

**R2-9 Air lọc quảng bá** (PLAN §1.3 mục 1): `RSRP ≥ Q_rxlevmin` là tiêu chí **chọn cell** của UE, không phải độ nhạy thu. UE ở −128 dBm sẽ không nhận được SIB1, nên không tính được Srxlev, mâu thuẫn với SPEC S0.2 ("UE tính toán tiêu chuẩn S theo SIB1") và T0.6. Sửa: Air dùng ngưỡng giải mã riêng (ví dụ SINR ≥ −6 dB hoặc RSRP ≥ −140 dBm, ghi trong config); UE tự tính S.
Kiểm: đặt UE ở RSRP −128 dBm thì trace có sự kiện `calc` với Srxlev ≈ −8 dB và **không** có RACH.

**R2-10 UE lạ và SUPI**: với SUCI null-scheme (mặc định, SPEC §3.4), MSIN đi bản rõ trong Registration Request. Điều kiện "trace không tiết lộ SUPI" (T2.6 ca 2) không bao giờ đạt. Chọn một trong hai: chạy ca này với ECIES Profile A, hoặc đổi điều kiện thành "Registration Reject không chứa thêm định danh nào ngoài những gì UE đã gửi".

**R2-11 thiếu thực thể** (PLAN §1.2): thêm MME#2 (T7.3b S10), eNB#2 (T7.4 X2/S1 HO), S-CSCF/I-CSCF hoặc ghi rõ "P-CSCF kiêm S-CSCF" (T7.5 cần 401 IMS-AKA), và N26 AMF↔MME (T8.2 EPS Fallback bằng HO). Kiểm: `grep -E "MME#2|eNB#2|S-CSCF|N26" PLAN.md` ≥ 4 dòng.

**R2-12 mục 3GPP mâu thuẫn** (`r2_coverage_check.py` (d)): một mục không thể là hai bản tin khác nhau.

| Dòng | Đang ghi | Mâu thuẫn với | Đúng (nguồn) |
|---|---|---|---|
| 41 / 51 | NGAP InitialContextSetupRequest/Response = TS 38.413 §9.2.1.1/§9.2.1.2 | dòng 69/72 PDUSessionResourceSetup Request/Response cùng mục | §9.2.2.1 / §9.2.2.2 (nhóm UE Context Management Messages) |
| 46 | UERadioCapabilityInfoIndication = §9.2.5.5 | §9.2.5.x là nhóm NAS Transport | tra lại TS 38.413 (nhóm UE Radio Capability Management) |
| 181 / 182 | EPS Authentication Request/Response = TS 24.301 §8.2.1/§8.2.2 | dòng 201/206 Attach Accept/Complete cùng mục | §8.2.7 / §8.2.8 (TS 24.301 xếp mục theo vần) |
| 145 / 146 | Deregistration Request = TS 24.501 §8.2.11 | dòng 68 DL NAS Transport cùng mục | §8.2.12 (UE khởi xướng) / §8.2.14 (mạng khởi xướng) |
| 239 / 240 | S1AP PathSwitchRequest/Ack = TS 36.413 §9.1.5.1/§9.1.5.2 | dòng 242/243 HandoverRequired/Request cùng mục | tra lại TS 36.413 §9.1.5 |

Thêm kiểm này vào `coverage_lint.py`: mục trần (không kèm tên bản tin) chỉ được gán cho một bản tin, hoặc cho đúng cặp yêu cầu/phản hồi của cùng một thao tác.

**R2-13 số liệu và thứ tự lệch giữa các file**

| Chỗ | File A | File B | Sửa |
|---|---|---|---|
| N310 / T310 | SPEC S6.1: n10 / 1000 ms | TASKS T6.1a: n20 / 2000 ms | chọn một |
| Timeout khi NF chết | SPEC §5.4: ≤ 2 s | TASKS T2.6 ca 4: ≤ 5 s | chọn một và nói rõ là đồng hồ thật hay SimClock |
| Cause UE lạ | SPEC §5.2: "#3 hoặc #7" | TASKS T2.6: #3 | chọn một, trích TS 24.501 |
| Thứ tự AN Release | TASKS T4.1: Nsmf_UpdateSMContext **trước** UEContextReleaseCommand | TS 23.502 §4.2.6: Release Request → Command → RRC Release → Release Complete → **rồi** Nsmf_UpdateSMContext → N4 Modification | sửa T4.1 |
| Reg Complete và ICS Response | COVERAGE 50 trước 51 | TASKS T2.5b: ICS Response trước Registration Complete | thống nhất theo trace tham chiếu |
| T3510 | SPEC S6.2: gộp T3510 (UE) vào "AMF phát lại … lần thứ 5" | TASKS T6.2a (đúng) | tách T3510 ra khỏi câu về AMF |
| Nhãn T3550 | TASKS T6.2a: "T3550 (Registration Request)", trích §5.5.1.2.7 (phía UE) | — | "T3550 (chờ Registration Complete)", trích mục abnormal phía mạng |
| MAC failure | SPEC S2.2/T2.2b: MAC failure ⇒ Authentication Reject | TS 24.501 §5.4.1.3.7: mạng có thể chạy Identification rồi xác thực lại; Reject thuộc §5.4.1.3.5 (RES* sai) | ghi rõ nhánh nào được mô phỏng và trích mục |
| Trạng thái sau Reject | TASKS T6.1b: mọi cause → `5GMM-DEREGISTERED.PLMN-SEARCH` | TS 24.501 §5.5.1.2.5: #3 coi USIM không hợp lệ, #11 thì PLMN-SEARCH | ghi trạng thái theo từng cause |
| T2.2b | trích TS 24.501 §8.2.3 | §8.2.3 là Authentication result; Authentication failure là §8.2.4 | sửa trích dẫn |

**R2-14 tính từ mơ hồ** (TASKS, chỉ tính trong khối "Nghiệm thu đo được"):
`chính xác ×9, hợp lệ ×5, trơn tru ×2, chuẩn xác ×1, hoàn hảo ×1, rõ ràng ×1, sạch sẽ ×1, đầy đủ ×1, ổn định ×1`.
Trong khi đó TASKS §1.3 tự cấm các từ này. T0.3a lại nghiệm thu collector bằng file của feasibility, thay vì sự kiện gửi qua TCP 9999. Kiểm:
`awk '/Nghiệm thu đo được/{f=1;next} /Lệnh test/{f=0} f' TASKS.md | grep -ciE "chính xác|trơn tru|hoàn hảo|sạch sẽ|rõ ràng|chuẩn xác|ổn định"` phải ra 0.

**R2-15 linh tinh**
* `requirements.txt`: `pytest>=8.0.0`, `numpy>=1.26.0`, `pyyaml>=6.0`, `aiohttp>=3.9.0` chưa ghim `==`.
* SPEC §3 (WSL2, Ubuntu 24.04, Open5GS, srsRAN, ZMQ, HTTP/1.1) và §6 (`tests/`) vẫn là chi tiết triển khai. Mẫu `Select-String` của Antigravity chỉ tìm `.py|.json|pytest|tshark` nên bỏ sót. Chuyển sang PLAN, SPEC chỉ giữ lý do.
* README §1 viết như đã có: "Triển khai … KDF (TS 33.501 Annex A), mã hóa SUCI ECIES Profile A". Chưa có code ECIES, và KDF chưa có vector chuẩn. Đổi sang thì tương lai hoặc ghi "dự kiến".
* `.git_admin` được **di chuyển** sang `D:\git_admin_trash` chứ chưa xóa. Đó vẫn là một git dir có remote `hieuvu0212/Emulation5G` và commit `23d8934` (commit này đã có trong `.git`). Nằm ngoài repo nên đạt yêu cầu "không có git dir thứ hai trong dự án". Đề xuất người dùng tự xóa để tránh push nhầm.

---

## 4. Khối dán sang Antigravity

```text
REVIEW 2 (Claude): CHƯA ĐẠT. Đã sửa đúng phần lớn Review 1 (xem REVIEW_LOG.md "Review 2" mục 2). Còn 3 mục CHẶN + các mục dưới.
Không viết code tính năng. Chỉ sửa tài liệu và tools/. Không push. Script đo: review/r2_*.py.

CHẶN
1. tools/feasibility/run_all.py báo xanh giả. Phép thử: đổi exported_pdu("nr-rrc.bcch.bch" thành "lte_rrc.bcch.bch"
   -> frame 1 chỉ còn "exported_pdu" nhưng script vẫn "ĐẠT 100%".
   - Cài tiêu chí (d): EXPECTED[(protocols, info)] cho từng frame + assert; thêm điều kiện "không frame nào chỉ là exported_pdu".
   - KDF: bỏ "[OK]" khi không có giá trị chuẩn để so (in [INFO]).
   - coverage_lint.py: cài quy tắc 3 mà docstring hứa; thêm kiểm "dissector có thật" và "frame tham chiếu trỏ tới file có thật".
   Xong khi: phép thử phá trên làm run_all.py exit != 0.
2. COVERAGE cột "Frame tham chiếu": 285/285 dòng trỏ vào docs/ref/*.pcapng chưa tồn tại (có cả PSS, calc, ECIES "#n").
   Ghi "chưa có (chờ T0.0)" hoặc "không áp dụng — kiểm bằng <test>". Không điền số frame trước khi bắt trace.
3. RSRP: PLAN §4.1 fc = 3.5 GHz nhưng vẫn dùng -78.8/-127.9; 13.54+68.087+10.881 = 92.51, không phải 89.8.
   Đúng: 3.5 GHz -> -81.66 / -130.82 dBm; 2.55 GHz (hệ số 39.08) -> -78.91 / -128.07 dBm.
   (-127.9 trong Review 1 là lỗi của reviewer, đã đính chính.) Chọn MỘT băng; SIB1 freqBandIndicatorNR phải khớp
   (n41 không chứa 3.5 GHz). Sinh con số bằng script rồi dán vào PLAN/SPEC S0.1–S0.2/TASKS T0.5.

CAO
4. Dissector: "lte_rrc.*" KHÔNG tồn tại (30 dòng COVERAGE + PLAN §2.2) -> dùng "lte-rrc.*" (gạch ngang; tên trường lọc mới dùng lte_rrc_).
   "http:json", "calc", "exported_pdu:*" không phải dissector. mac-nr/mac-lte qua Exported PDU rơi về data:
   dùng framing UDP mac-nr/mac-lte có tag ngữ cảnh, chạy thử trước khi ghi. Msg1 không phải MAC PDU, không ghi pcap.
5. SimClock: viết giao thức nhiều tiến trình (collector phát TICK{t_ms}; NF xin GRANT trước khi gửi khi đang bước;
   kết nối TCP 9999 thành hai chiều). Khối TraceEvent PLAN §5 lỗi TypeError (trường có mặc định đứng trước) -> sửa;
   mọi khối Python trong PLAN phải exec được.
6. Khóa AS (PLAN §1.4): theo TS 33.501 Bảng A.8-1, K_RRCenc = KDF(K_gNB, 0x69, 0x03, alg),
   K_RRCint = KDF(K_gNB, 0x69, 0x04, alg) (UP: 0x05/0x06). Ghi rõ COUNT/BEARER/DIRECTION cho NIA2/NEA2.
7. T0.0: srsUE + Open5GS không có IMS -> không bắt được ref_4g_volte. Thêm IMS core (Kamailio P/S/I-CSCF, HSS có Cx,
   PCRF có Rx) và SIP client trên TUN; ghi phiên bản. Tách T0.0a/b/c. Bỏ phụ thuộc T0.0 khỏi T0.1/T0.2a/T0.3a/T0.4/T7.1
   (máy chưa có WSL; T0.1 đã chạy được không cần trace).

TRUNG BÌNH / THẤP
8. SBI: generate-auth-data là POST (TS 29.503); 5g-aka-confirmation là PUT (TS 29.509); không phải "4 bản tin" mà là 6 (8 nếu có auth-events).
   TraceEvent.proto "http2" -> "http".
9. Air không được lọc theo Q_rxlevmin (UE -128 dBm sẽ không có SIB1 để tính S). Dùng ngưỡng giải mã riêng trong config.
10. "UE lạ: trace không lộ SUPI" không đạt với null-scheme mặc định -> chạy ca này với ECIES hoặc đổi điều kiện.
11. PLAN §1.2 thêm MME#2, eNB#2, S-CSCF (hoặc ghi P-CSCF kiêm), N26.
12. Sửa mục 3GPP mâu thuẫn: dòng 41/51 (ICS là TS 38.413 §9.2.2.x), 46, 181/182 (TS 24.301 §8.2.7/8.2.8),
    145/146 (TS 24.501 §8.2.12/§8.2.14), 239/240.
13. Thống nhất: N310/T310 (SPEC 10/1000 vs TASKS 20/2000), timeout NF (2 s vs 5 s, đồng hồ nào), cause UE lạ;
    T4.1 Nsmf_UpdateSMContext đặt SAU UEContextReleaseComplete (TS 23.502 §4.2.6);
    COVERAGE 50/51 khớp T2.5b; SPEC S6.2 tách T3510 (UE) khỏi câu "AMF phát lại"; T6.2a nhãn T3550;
    MAC failure -> trích TS 24.501 §5.4.1.3.7 (Reject là §5.4.1.3.5); T6.1b trạng thái theo từng cause; T2.2b §8.2.4.
14. TASKS nghiệm thu còn 22 tính từ mơ hồ (chính xác x9, trơn tru x2, ...) -> thay bằng số/lệnh. T0.3a phải nghiệm thu
    bằng sự kiện gửi qua TCP 9999, không bằng file feasibility.
15. Ghim == cho pytest/numpy/pyyaml/aiohttp; chuyển SPEC §3 và chữ "tests/" sang PLAN; README không tuyên bố ECIES/KDF đã cài.

Xong: cập nhật README, tạo REVIEW_REQUEST.md dán output thật (kèm output của phép thử phá ở mục 1), dừng chờ Review 3.
```


---
---

# Review 3: Đặc tả và kế hoạch (sau khi sửa theo Review 2)

Ngày: 2026-11-01. Trạng thái repo: chưa commit (6 file sửa, 5 mục mới chưa track), `HEAD` = `origin/main` = `74f19d8`, không có push mới.
Đầu vào: `REVIEW_REQUEST.md` (Review 3), SPEC/PLAN/TASKS/COVERAGE/README, `tools/` (thêm `radio_numbers.py`, 2 script thử phá), `requirements.txt`.

## Kết luận: **ĐẠT** cho pha đặc tả và kế hoạch, được bắt đầu viết code từ T0.1

* Cả 3 mục chặn của Review 2 đã được gỡ. Tôi kiểm lại bằng **đột biến do tôi tự chọn**, không chỉ chạy phép thử phá của Antigravity: 9/10 đột biến bị bắt đúng (mục 2.2).
* Còn 9 mục phải sửa (mục 3). Không mục nào chặn T0.1, T0.2a, T0.2b, T0.2c hay T0.5. Mỗi mục ghi rõ **phải xong trước task nào**. Riêng R3-1 và R3-2 phải xong trước khi đóng **T0.3a** (module xuất pcapng).

---

## 1. Lệnh chạy lại (PowerShell, đứng ở `D:\InternViettel\Emu5G`)

```powershell
$env:PYTHONIOENCODING="utf-8"; $P="review\.venv\Scripts\python.exe"
& $P tools\feasibility\run_all.py                  # exit 0, 5 điều kiện, 11/11 frame
& $P tools\coverage_lint.py                        # exit 0
& $P tools\feasibility\test_mutation_run_all.py    # của Antigravity: exit 0 (đột biến bị bắt)
& $P tools\test_mutation_coverage_lint.py          # của Antigravity: exit 0 (đột biến bị bắt)
& $P tools\feasibility\radio_numbers.py            # -78.91 / -128.07 dBm
& $P review\r3_mutations.py                        # 10 đột biến của reviewer
& $P review\r3_mac_framing.py                      # MAC-NR/MAC-LTE qua UDP, có và không có heuristic
& $P review\r2_plan_checks.py ; & $P review\r2_coverage_check.py ; & $P review\r2_dissector_names.py
```

---

## 2. Đã đo và xác nhận đúng

### 2.1 Ba mục chặn của Review 2

| Mục | Đo lại | Kết quả |
|---|---|---|
| R2-1 báo xanh giả | `run_all.py` | exit 0; có bước `[OK ] tshark frame protocols & info: 11/11 khung khớp chuẩn`; `EXPECTED_FRAMES` có 11 dòng (`run_all.py:477-489`), assert số frame, `proto != "exported_pdu"`, protocols và Info. KDF giờ in `[INFO]` thay cho `[OK]` |
| R2-1 thử phá của Antigravity | `test_mutation_run_all.py`, `test_mutation_coverage_lint.py` | exit 0; bản đột biến exit 1 với `AssertionError: Frame 1 giải mã thất bại…` và `Dissector không hợp lệ: 'lte_rrc.ul.dcch'`. Bản sao đột biến được dọn sau khi chạy (không còn `run_all_mutated.py`) |
| R2-2 frame bịa | `r2_coverage_check.py` (b) | 0 dòng trỏ vào `file#n`: 141 `chưa có (chờ T0.0a)`, 92 `(chờ T0.0b)`, 38 `(chờ T0.0c)`, 14 `không áp dụng — kiểm bằng tests/…`; "số frame trùng STT" = 0/285 |
| R2-3 RSRP | `radio_numbers.py`, PLAN §4, SPEC S0.1–S0.2, TASKS T0.5 | Một băng duy nhất n41 / 2.55 GHz / NR-ARFCN 510000 (khớp `freqBandIndicatorNR = 41` của SIB1); d'BP = 408.00 m (4·24·0.5·2.55e9/3e8 ✔); RSRP −78.91 / −128.07 dBm; Srxlev +41.09 / −8.07 dB; khoảng T0.5 `[−79.0, −78.8]` và `[−128.2, −128.0]` chứa đúng giá trị |

### 2.2 Đột biến độc lập của reviewer (`review/r3_mutations.py`)

```
run_all.py:
  [ĐÚNG] M1 NGAP PPID 60 -> 61 (thành XnAP)        exit=1  AssertionError: Có gói Malformed: [... XnAP 134 RRCTransfer[Malformed ...
  [ĐÚNG] M2 LTE SIB2 gắn tag bcch.bch              exit=1  AssertionError: Frame 7 Info không khớp: nhận 'MasterInformationBlock (SFN=0)' ...
  [SAI ] M3 CRC32c SCTP sai 1 bit                  exit=0  TOÀN BỘ KIỂM THỬ KHẢ THI (FEASIBILITY) ĐẠT 100%!      <- R3-2
  [ĐÚNG] M4 NAS hỏng (7e0041010203 cũ của PLAN)    exit=1  AssertionError: Có gói Malformed: [... NGAP/NAS-5GS ...
  [ĐÚNG] M5 bỏ frame PFCP                          exit=1  AssertionError: Số khung không khớp: nhận 10, mong đợi 11
coverage_lint.py:
  [ĐÚNG] C1 frame tham chiếu bịa (file chưa có)    exit=1  [FAIL] Phát hiện 1 lỗi cột Frame tham chiếu
  [ĐÚNG] C2 tên bản tin gộp ' / '                  exit=1  [FAIL] Phát hiện 1 dòng gộp bản tin
  [ĐÚNG] C3 dissector http:json                    exit=1  [FAIL] Phát hiện 1 lỗi tên dissector
  [ĐÚNG] C4 mục 3GPP trùng 2 bản tin               exit=1  [FAIL] Phát hiện 1 mục 3GPP trần bị gán trùng ...
  [ĐÚNG] C5 mục 3GPP vô nghĩa 'TS 99.999 §1'       exit=0  (mong đợi PASS: lint không kiểm nội dung mục, xem R3-4)
```

### 2.3 Các mục Cao, Trung bình, Thấp của Review 2

| Mục | Đo lại | Kết quả |
|---|---|---|
| R2-4 dissector | phân bố cột 5 của COVERAGE | Không còn `lte_rrc.*`, `http:json`, `calc`, `exported_pdu:*`; có 14 dòng `không có trong pcap` (PHY, calc, crypto, Msg1); Msg1 NR/LTE là `PHY Event` |
| R2-5 SimClock, TraceEvent | `exec` mọi khối ```python trong PLAN | khối 1 (TraceEvent, 19 dòng) OK; khối 2 (SimClock, 44 dòng) OK. PLAN §8.3 có giao thức TICK / LocalClock / SEND_REQ / GRANT trên TCP 9999 hai chiều |
| R2-6 khóa AS | PLAN §1.4 | K_RRCint P0 = 0x04, K_RRCenc 0x03, K_UPenc 0x05, K_UPint 0x06, FC 0x69, P1 0x02: đúng Bảng A.8-1. BEARER = SRB id − 1 (SRB1 → 0, SRB2 → 1) ✔ |
| R2-7 T0.0 | TASKS | Tách T0.0a/b/c; chỉ T0.0c (phụ thuộc T0.0b) và T8.3 phụ thuộc T0.0x; có phiên bản Open5GS v2.7.2, srsRAN Project v24.10, Kamailio v5.8 |
| R2-8 SBI | TASKS T2.2a dòng 258, 261, 264 | `POST …/generate-auth-data`, `PUT …/5g-aka-confirmation`, "6 bản tin (3 cặp)"; PLAN §5 `proto` = `http` |
| R2-9 Air | PLAN §1.3 | Lọc theo ngưỡng nhạy thu trong config, "tuyệt đối không lọc theo Q_rxlevmin" |
| R2-11 thực thể | PLAN §1.2 | Có MME#2 `.27`, eNB#2 `.28`, S-CSCF `.29`, N26 `AMF .5:2123 ↔ MME .21:2123` |
| R2-12 mục trùng | `r2_coverage_check.py` (d) | 0 mục bị gán trùng. Đã sửa đúng: ICS §9.2.2.1/§9.2.2.2, EPS Auth TS 24.301 §8.2.7/§8.2.8, Deregistration §8.2.12, S1AP PathSwitch §9.1.5.8/§9.1.5.9 |
| R2-13 lệch số liệu | SPEC/TASKS | N310 = 20 / T310 = 2000 ms ở cả hai file; cause UE lạ = #3 ở cả hai; timeout NF ≤ 5 s; T4.1 đặt Nsmf_UpdateSMContext **sau** UEContextReleaseComplete; COVERAGE 50 = ICS Response, 51 = Registration Complete (khớp T2.5b) |
| R2-14 tính từ | `awk …Nghiệm thu… \| grep -ciE …` | **0** |
| R2-15 | `requirements.txt` | 6/6 gói ghim `==` (`pytest==8.3.3`, `numpy==2.1.2`, `pyyaml==6.0.2`, `aiohttp==3.10.10`) |
| R2-15 | SPEC | Không còn WSL/Ubuntu/Open5GS/srsRAN/ZMQ/HTTP/1.1/`tests/`; còn 3 chữ "Wireshark", đều trong câu nói về kết quả người học thấy, chấp nhận được |
| Git | `find`, `git status`, `git log` | Chỉ một `Emu5G/.git`; remote `hieuvu0212/Emulation5G`, nhánh `main`; không commit hay push mới. `D:\git_admin_trash` vẫn còn: việc của người dùng |

### 2.4 Cách đóng gói MAC mà PLAN chọn: chạy được (`review/r3_mac_framing.py`)

```
mặc định (không bật heuristic):
    1  eth:ethertype:ip:udp:data   40000 → 9999 Len=21
    2  eth:ethertype:ip:udp:data   40000 → 9999 Len=21              malformed/expert>=warning: 0
--enable-heuristic mac_nr_udp + mac_lte_udp:
    1  eth:ethertype:ip:udp:mac-nr   RAR (RA-RNTI=16) (RAPID=23 TA=16 Temp C-RNTI=17921)
    2  eth:ethertype:ip:udp:mac-lte  RAR (RA-RNTI=2, SFN=0, SF=0) (RAPID=23: TA=10, UL-Grant=4660, Temp C-RNTI=18091)
```
Framing `"mac-nr"`/`"mac-lte"` + radioType + direction + rntiType + tag RNTI (0x02) + tag payload (0x01) giải mã đúng RAR, với **điều kiện bật heuristic** (xem R3-1).

---

## 3. Phải sửa (xếp theo mức nguy hiểm; cột cuối là task phải chờ mục này xong)

| # | Mức | Vấn đề | Tự kiểm lại bằng | Xong trước |
|---|---|---|---|---|
| R3-1 | Cao | Heuristic `mac_nr_udp`/`mac_lte_udp` **mặc định tắt**: không bật thì Msg2 RAR rơi về `udp:data` mà vẫn 0 malformed. PLAN §2.2/§2.3 và các lệnh tshark trong TASKS không nhắc đến cờ này | `r3_mac_framing.py` | T0.3a, T1.1 |
| R3-2 | Trung bình | Không bước kiểm nào phát hiện CRC32c SCTP sai (đột biến M3 lọt), trong khi PLAN §2.1 bắt CRC phải đúng | `r3_mutations.py` M3 | T0.3a |
| R3-3 | Trung bình | Trace tham chiếu T0.0a/b được bắt nhưng không task nào dùng: không task nào điền cột 7 của COVERAGE, so IE, hay đối chuẩn KDF (dù `run_all.py` hứa "chờ đối chuẩn trace Open5GS sau T0.0a"). T7.5 so với `ref_4g_volte.pcapng` mà không phụ thuộc T0.0c | `awk` phụ thuộc ở mục R3-3 | T2.5b, T7.5 |
| R3-4 | Trung bình | 4 dòng COVERAGE sai mục TS 38.413 (lint không bắt được vì mục không trùng): 46 UERadioCapabilityInfoIndication §9.2.14.1 → **§9.2.13.1**; 91/92/94 UEContextRelease Request/Command/Complete §9.2.4.1–3 → **§9.2.2.4/§9.2.2.5/§9.2.2.6** | nguồn ở R3-4 | T0.4 |
| R3-5 | Trung bình | SimClock: phát hiện collector chết đo bằng "≤ 5 s **SimClock**", mà khi collector chết thì không còn TICK, nên SimClock đứng yên và điều kiện không bao giờ xảy ra. Chưa quy định nhịp TICK (mấy ms đồng hồ thật ứng với mấy ms ảo) và `delta_ms` khi bấm Next | PLAN §8.3 mục 1 và 4, §6.2 bước 6 | T0.2a |
| R3-6 | Thấp | PLAN §2.2 ghi "MAC-NR (Msg2 RAR, **Paging CE**)": NR không có MAC CE cho paging; paging là RRC trên PCCH (đã có dòng `nr-rrc.pcch`) | PLAN dòng 156 | T0.3a |
| R3-7 | Thấp | README §1 viết "Triển khai Milenage (TS 35.208 Test Sets 1..6) và NIA2" ở thì hiện tại, nhưng `run_all.py` chỉ kiểm Test Set 1 và chưa có NIA2 | README dòng 17; `grep "Test Set" run_all.py` | T0.1 |
| R3-8 | Thấp | PLAN §1.2 có cả "P-CSCF / S-CSCF" kiêm nhiệm ở `.26` **và** "S-CSCF (Stand-alone)" ở `.29`; chọn một | PLAN §1.2 | T7.5 |
| R3-9 | Thấp | Bảng cell: eNB "1.8 GHz (EARFCN 1500)" thực ra là 1835 MHz (Band 3: F_DL = 1805 + 0.1·(1500 − 1200)); Air "RSRP ≥ −140 dBm **hoặc** SINR ≥ −6 dB" chưa chọn một; `SimClock._cond` khai báo nhưng không dùng | PLAN §4.2, §1.3, §8.2 | T0.2b, T0.5 |

---

### R3-1. MAC-NR/MAC-LTE cần bật heuristic

**Vấn đề**: đo ở mục 2.4. Không bật heuristic thì frame RAR ra `eth:ethertype:ip:udp:data`. Điều kiện 1, 2, 5 đều qua; chỉ điều kiện 3 (`data && !gtp …`) bắt được, và chỉ khi lệnh tshark chạy **không** có cờ. Người học mở pcap bằng Wireshark GUI mặc định cũng chỉ thấy "Data".
**File cần sửa**

| Thứ tự | File | Việc |
|---|---|---|
| 1 | PLAN §2.2 dòng MAC-NR/MAC-LTE | ghi rõ: cần `--enable-heuristic mac_nr_udp` / `mac_lte_udp`; cổng UDP đích cố định (ví dụ 9999 hoặc cổng riêng ghi trong config) |
| 2 | PLAN §2.3 | 5 lệnh tshark đều thêm hai cờ trên (để MAC được giải mã), và giữ điều kiện 3 |
| 3 | `tools/feasibility/run_all.py` | thêm frame 12 = MAC-NR RAR, frame 13 = MAC-LTE RAR vào `EXPECTED_FRAMES`; truyền cờ heuristic cho mọi lệnh tshark |
| 4 | README hoặc `docs/` | hướng dẫn người học bật hai heuristic trong Wireshark GUI (Analyze → Enabled Protocols), hoặc kèm file profile Wireshark có sẵn `heuristic_protos` |

**Cách code**: dùng đúng định dạng của `review/r3_mac_framing.py`: `b"mac-nr" + [radioType, direction, rntiType] + 0x02 RNTI(2B) + 0x01 + payload`. Tham số không được đổi:

| Tham số | Giá trị | Vì sao |
|---|---|---|
| rntiType cho RAR | 2 (RA-RNTI) | khác giá trị này thì dissector không parse payload thành RAR |
| tag payload | 0x01, đặt **cuối cùng** | mọi byte sau tag này được coi là MAC PDU |

**⚠️ Bẫy bảo mật**: không có.
**⚠️ Bẫy dữ liệu và lỗi**: payload RAR NR là 1 byte subheader (E/T/RAPID) + 7 byte MAC RAR (TA 12 bit, UL grant 27 bit, TC-RNTI 16 bit); bản LTE là 6 byte. Sai độ dài thì Wireshark báo malformed.
**Cách test**: `run_all.py` có 13/13 frame; phép thử phá: bỏ cờ heuristic khỏi lệnh tshark thì `run_all.py` phải exit ≠ 0 ở frame 12.
**Xong là khi nào**: PLAN, run_all và hướng dẫn người học đều có cờ; 13/13 frame khớp.

### R3-2. Kiểm CRC32c của SCTP

**Vấn đề**: đột biến M3 (CRC sai 1 bit) cho exit 0. tshark mặc định không kiểm checksum SCTP.
**File cần sửa**: `run_all.py` và PLAN §2.3 thêm điều kiện 6: `tshark -o sctp.checksum:crc32c -r f -Y "sctp.checksum.status == 0"` ra 0 dòng (0 = Bad; ở Review 1, mục 2.3, frame đúng cho status = 2 Good).
**Cách code**: một lệnh tshark nữa trong `test_pcapng`; không tự tính lại CRC trong Python để so, vì như vậy là kiểm hàm bằng chính nó.
**⚠️ Bẫy dữ liệu và lỗi**: CRC32c ghi **little-endian** (RFC 4960 phụ lục B); đổi sang big-endian thì Wireshark báo Bad.
**Cách test**: chạy lại `review\r3_mutations.py`: M3 phải chuyển sang `[ĐÚNG] exit=1`.
**Xong là khi nào**: 10/10 đột biến của reviewer cho kết quả ĐÚNG.

### R3-3. Trace tham chiếu được bắt nhưng không task nào dùng

**Vấn đề**:
```
awk '/^### \[T/{t=$0} /Phụ thuộc/{if ($0 ~ /T0\.0[abc]/) print t}' TASKS.md
  -> chỉ [T0.0c] và [T8.3]
```
T7.5 (dòng nghiệm thu "khớp 100% `docs/ref/ref_4g_volte.pcapng`") chỉ phụ thuộc T7.2b, tức là vi phạm thứ tự phụ thuộc. 271 dòng COVERAGE ghi "chưa có (chờ T0.0x)" nhưng không task nào có việc điền lại chúng.
**Sửa**: thêm task `[T0.0d] [P]`: so trace emulator với trace tham chiếu (thứ tự bản tin, tập IE bắt buộc), điền cột 7 của COVERAGE bằng `file#n` có thật, và đối chuẩn K_AUSF…K_gNB với log khóa của Open5GS/srsRAN. Phụ thuộc: T0.0a + T2.5b (5G), T0.0b + T7.2b (4G). Thêm "T0.0c" vào phụ thuộc của T7.5.
**Cách test**: `coverage_lint.py` (quy tắc 4 đã có) phải exit 0 sau khi điền `file#n`; số dòng "chưa có" giảm theo từng trace.
**Xong là khi nào**: mọi task có so với `docs/ref/` đều phụ thuộc đúng T0.0x.

### R3-4 → R3-9 (mỗi mục: vấn đề → sửa → kiểm, như bảng ở mục 3)

* **R3-4**: nguồn là bản sao TS 38.413 trên iTecSpec: [§9.2.2.4 UE CONTEXT RELEASE REQUEST](https://www.itecspec.com/3gpp/38.413/s/9.2.2.4), [§9.2.2.6 UE CONTEXT RELEASE COMPLETE](https://itecspec.com/3gpp/38.413/s/9.2.2.6), [§9.2.13.1 UE RADIO CAPABILITY INFO INDICATION](https://itecspec.com/3gpp/38.413/s/9.2.13.1). Dòng 106 NGAP Paging (§9.2.7.1) cũng đáng nghi, vì §9.2.4 là nhóm Paging trong TS 38.413: cần tra lại. Hai dòng đã sửa ở Review 2 cũng phải tra từ văn bản chuẩn chứ không đoán: dòng 46 (đã đổi sang §9.2.14.1, vẫn sai) là ví dụ.
* **R3-5**: phát hiện collector chết phải đo bằng **đồng hồ thật** (`time.monotonic()`; ví dụ 3 s không nhận TICK thì coi là chết); ghi nhịp TICK, ví dụ mỗi 10 ms thật phát `TICK +10`; ghi `delta_ms` khi bấm Next, ví dụ "tiến tới hạn của timer gần nhất hoặc +1 ms". Kiểm: tắt collector thì NF in WARNING trong ≤ 3 s đồng hồ thật.
* **R3-6**: xóa "Paging CE" khỏi PLAN dòng 156.
* **R3-7**: README đổi thành "Dự kiến triển khai …" hoặc chỉ ghi những gì `run_all.py` đã kiểm (Test Set 1).
* **R3-8**: bỏ một trong hai S-CSCF ở PLAN §1.2.
* **R3-9**: ghi `fc = 1.835 GHz (EARFCN 1500)` hoặc đổi EARFCN cho khớp; chọn **một** ngưỡng nhạy thu cho Air; xóa `_cond` hoặc dùng nó.

---

## 4. Khối dán sang Antigravity

```text
REVIEW 3 (Claude): ĐẠT pha đặc tả và kế hoạch. ĐƯỢC BẮT ĐẦU VIẾT CODE từ T0.1, theo đúng thứ tự TASKS.
Chi tiết, số đo: Emu5G/REVIEW_LOG.md mục "Review 3". Đột biến của reviewer: review/r3_mutations.py.
Không push. Sau mỗi task: cập nhật README, ghi REVIEW_REQUEST.md (lệnh + output nguyên văn), dừng chờ nghiệm thu.

Sửa tài liệu sau đây TRƯỚC task ghi trong ngoặc (làm chung lượt với task đó cũng được):
1. (trước T0.3a, T1.1) MAC-NR/MAC-LTE qua UDP cần bật heuristic: thêm "--enable-heuristic mac_nr_udp --enable-heuristic mac_lte_udp"
   vào PLAN §2.2/§2.3 và mọi lệnh tshark; thêm frame MAC-NR RAR và MAC-LTE RAR vào EXPECTED_FRAMES của run_all.py;
   hướng dẫn người học bật heuristic trong Wireshark GUI. Mẫu framing chạy được: review/r3_mac_framing.py.
2. (trước T0.3a) Thêm điều kiện 6: tshark -o sctp.checksum:crc32c -Y "sctp.checksum.status == 0" -> 0 dòng.
   Kiểm: review/r3_mutations.py M3 (CRC sai 1 bit) phải exit 1; hiện đang lọt.
3. (trước T2.5b, T7.5) Thêm task [T0.0d]: so trace emulator với docs/ref (thứ tự, IE bắt buộc), điền cột 7 COVERAGE bằng file#n thật,
   đối chuẩn K_AUSF..K_gNB với log Open5GS/srsRAN. T7.5 phải phụ thuộc T0.0c.
4. (trước T0.4) COVERAGE sửa mục TS 38.413: dòng 46 -> §9.2.13.1; dòng 91/92/94 -> §9.2.2.4/§9.2.2.5/§9.2.2.6;
   tra lại dòng 106 (Paging). Tra từ văn bản chuẩn, không đoán.
5. (trước T0.2a) SimClock: phát hiện collector chết bằng đồng hồ thật (time.monotonic), không bằng SimClock;
   ghi nhịp TICK (ví dụ 10 ms thật = +10 ms ảo) và delta_ms khi bấm Next.
6. (nhỏ) PLAN bỏ "Paging CE"; README không ghi "Test Sets 1..6, NIA2" ở thì hiện tại; bỏ một trong hai S-CSCF (.26/.29);
   eNB EARFCN 1500 = 1835 MHz; chọn một ngưỡng nhạy thu cho Air; xóa SimClock._cond không dùng.

Thứ tự làm đề xuất: T0.1 -> T0.2a -> T0.2c -> T0.2b -> T0.5 -> (sửa 1,2) -> T0.3a -> ...
Gửi nghiệm thu sau T0.1 (Milenage Test Sets 1..6 + KDF) trước khi đi tiếp.
```


---
---

# Review 4: Nghiệm thu Task T0.1 (Milenage và KDF)

Ngày: 2026-11-01. Commit mốc tài liệu `e70d0a1` (local, **chưa push**: `git ls-remote` vẫn `74f19d8`). Code T0.1 chưa commit: `emu5g/`, `tests/`, `pytest.ini`.
Đầu vào: `REVIEW_REQUEST.md` (T0.1), `emu5g/crypto/milenage.py`, `emu5g/crypto/kdf.py`, `tests/test_t0_1_crypto.py`.

## Kết luận: **CHƯA ĐẠT**: Milenage đạt, KDF chưa có test thật

* **Milenage: ĐẠT.** Đầu vào và giá trị mong đợi của Test Set 1, 3, 4, 5, 6 khớp **65/65** với văn bản TS 35.208 V4.0.0. Test bắt được **5/5** đột biến thuật toán.
* **KDF: CHƯA ĐẠT.** Test chỉ kiểm độ dài khóa. Phép thử "RFC 4231 TC2" gọi thẳng `cryptography.hmac`, **không đi qua `emu5g.crypto.kdf`**. Kết quả: 6/6 đột biến KDF (sai FC, sai P0, sai độ dài Li, cắt nhầm 128 bit) đều **lọt**, cả lỗi cũ `K_RRCint P0 = 0x02` của PLAN. Toàn bộ Story 2 (5G-AKA, NAS/AS security) dùng KDF.

---

## 1. Lệnh chạy lại (PowerShell, đứng ở `D:\InternViettel\Emu5G`)

```powershell
$env:PYTHONIOENCODING="utf-8"; $P="review\.venv\Scripts\python.exe"
& $P -m pip install -r requirements.txt          # venv reviewer giờ có đúng phiên bản ghim
& $P -m pytest tests/test_t0_1_crypto.py -v -s   # 8 passed
& $P review\t01_crosscheck.py                    # Milenage/KDF độc lập của reviewer vs code emu5g
& $P review\t01_vs_ts35208.py <35208.txt>        # so với văn bản TS 35.208 V4.0.0 (pdftotext -layout)
& $P review\t01_mutations.py                     # 11 đột biến vào emu5g/crypto
```
Nguồn văn bản chuẩn: [3GPP TS 35.208 V4.0.0 (ETSI)](https://portal.etsi.org/new3g/TB/other/algorithms/35208-400.pdf). Trích chữ bằng `pdftotext -layout` (công cụ có sẵn trong Git Bash `/ucrt64/bin`).

---

## 2. Đã đo và xác nhận đúng

| Hạng mục | Đo | Kết quả |
|---|---|---|
| Test của Antigravity | `pytest tests/test_t0_1_crypto.py -v` (pytest 8.3.3, cài từ `requirements.txt`) | `8 passed in 0.33s` |
| Vector so với văn bản chuẩn | `t01_vs_ts35208.py` | set1, set3, set4, set5, set6: **KHỚP 13/13** mỗi bộ (K, RAND, SQN, AMF, OP, OPc, f1, f1*, f2, f5, f3, f4, f5*) |
| Milenage độc lập | `t01_crosscheck.py` (1): Milenage của reviewer (`review/r1_crypto_check.py`, viết ở Review 1) chạy trên 6 bộ đầu vào của test | 6/6 bộ, 0 giá trị lệch |
| Đột biến Milenage | `t01_mutations.py` A1–A5 (r5, c5, chiều xoay, f1* lấy nhầm nửa, RES lấy nhầm nửa) | **5/5 bị bắt** (`6 failed, 2 passed`) |
| Khung KDF | `t01_crosscheck.py` (2): `kdf(key,0x6A,P0,P1)` so với `HMAC(key, FC‖P0‖L0‖P1‖L1)` do reviewer tự dựng | True |
| Chuỗi khóa | K_AUSF, K_SEAF, K_AMF, K_NASint, K_NASenc, K_gNB của `emu5g` so với `r1_crypto_check.py` | trùng cả 6 (hai bản viết độc lập cho cùng kết quả; đây **chưa** phải vector 3GPP) |
| Khóa AS | `derive_k_rrc_int` P0 = 0x04, `derive_k_rrc_enc` P0 = 0x03 (`kdf.py`) | đúng TS 33.501 Bảng A.8-1 (R2-6 đã thực hiện trong code) |
| Thư viện | `kdf.py`, `milenage.py` chỉ import `cryptography` | không có CryptoMobile, không cần MSVC |
| R3-5 | PLAN §8.3 dòng 482, 492–493 | TICK mỗi 10 ms thật; phát hiện collector chết bằng `time.monotonic()` > 3.0 s |
| R3-6..R3-9 | PLAN | bỏ "Paging CE"; giữ một S-CSCF (`.26`); eNB 1.835 GHz; ngưỡng Air chỉ còn RSRP ≥ −140 dBm |
| Git | `git log`, `git ls-remote origin` | commit `e70d0a1` có đủ tài liệu và `review/`; không push; `.gitignore` loại `review/.venv`, `out/`, `*.pcapng`, `__pycache__/` |

---

## 3. Phải sửa

| # | Mức | Vấn đề | Tự kiểm lại bằng | Xong trước |
|---|---|---|---|---|
| T01-1 | **Chặn T0.1** | Test KDF không kiểm hàm KDF: 0/6 đột biến bị bắt | `review\t01_mutations.py` → B1–B6 phải chuyển sang BẮT ĐƯỢC | đóng T0.1 |
| T01-2 | Trung bình | `derive_k_amf("imsi-001010000000001")` cho khóa **khác** `derive_k_amf("001010000000001")`, không báo lỗi gì | `t01_crosscheck.py` dòng cuối: `False` | T2.2a |
| T01-3 | Thấp | Test "set2" ghi nguồn "TS 35.208 §4.3.2", nhưng trong TS 35.208 §4.3.2 **giống hệt** §4.3.1 (`t01_vs_ts35208.py`: `§4.3.2 giống hệt §4.3.1: True`). Bộ vector K = 0396eb31… là thật (OPc `53c15671…` có trong tài liệu SAGE [S3-020238](https://3gpp.org/FTP/tsg_sa/WG3_Security/TSGS3_23_Victoria/Docs/PDF/S3-020238.pdf)), nhưng nguồn ghi sai | `t01_vs_ts35208.py` | đóng T0.1 |
| T01-4 | Thấp | TS 35.208 có Test Set 1..20 (mục lục §4.3.1–§4.3.20); TASKS chỉ đòi 1..6. Thêm 7..20 gần như không tốn gì (parse sẵn bằng `t01_vs_ts35208.py`) | — | tùy chọn |

### T01-1. Test KDF phải kiểm chính hàm KDF

**Vấn đề (đã đo, `review/t01_mutations.py`)**
```
[LỌT    ] B1 KDF: độ dài Li 1 byte thay vì 2         -> 8 passed
[LỌT    ] B2 RES* lấy 128 bit đầu thay vì cuối       -> 8 passed
[LỌT    ] B3 K_gNB access type 3GPP = 0x02           -> 8 passed
[LỌT    ] B4 K_NASint dùng P0 0x01 (của enc)         -> 8 passed
[LỌT    ] B5 K_SEAF FC 0x6C -> 0x6D                  -> 8 passed
[LỌT    ] B6 K_RRCint P0 0x04 -> 0x02 (lỗi cũ PLAN)  -> 8 passed
```
`tests/test_t0_1_crypto.py::test_kdf_rfc4231_tc2_and_5g_chain` tính RFC 4231 bằng `hmac.HMAC(...)` trực tiếp, rồi với chuỗi 5G chỉ `assert len(...) == 32/16`. Mọi KDF trả 32 byte đều qua.

**File cần sửa**: `tests/test_t0_1_crypto.py` (sửa). Không cần đổi `kdf.py`, trừ T01-2.

**Cách code**: ba lớp kiểm, không cần vector 3GPP (vì không có):
1. **Khung chuỗi S** viết tay bằng hex: ví dụ `kdf(b'\x0b'*32, 0x6C, b'AB')` phải bằng `HMAC(b'\x0b'*32, bytes.fromhex('6c' '4142' '0002'))`. Chuỗi S ghi **literal** trong test, không dựng bằng vòng lặp giống `kdf()`. Bắt được B1.
2. **Bảng hằng số theo chuẩn**: một test duyệt bảng, mỗi dòng ghi mục TS 33.501:

   | Hàm | FC | P0 | Cắt | Mục |
   |---|---|---|---|---|
   | derive_k_ausf | 0x6A | SNN, SQN⊕AK | 256 bit | A.2 |
   | derive_res_star | 0x6B | SNN, RAND, RES | **128 bit cuối** | A.4 |
   | derive_k_seaf | 0x6C | SNN | 256 | A.6 |
   | derive_k_amf | 0x6D | SUPI, ABBA | 256 | A.7 |
   | derive_k_nas_enc / int | 0x69 | 0x01 / 0x02, alg | 128 cuối | A.8 |
   | derive_k_rrc_enc / int | 0x69 | 0x03 / 0x04, alg | 128 cuối | A.8 |
   | derive_k_gnb | 0x6E | UL NAS COUNT (4 B), 0x01 (3GPP) | 256 | A.9 |

   Mỗi dòng: `assert derive_x(...) == kdf(key, FC, *P)[slice]`, với FC/P0/slice **chép từ bảng**, không lấy từ code. Bắt được B2–B6.
3. **Giá trị đóng băng đối chuẩn chéo**: dùng 9 giá trị K_AUSF … K_RRCint mà test đang in (đã trùng với cài đặt độc lập của reviewer). Ghi rõ trong test: "đối chuẩn chéo 2 cài đặt; thay bằng giá trị Open5GS khi xong T0.0d".

Cách đã LOẠI BỎ: giữ RFC 4231 như là "test KDF". RFC 4231 kiểm HMAC của thư viện, không kiểm cách `kdf()` ghép FC‖P‖L. Vẫn giữ test này, nhưng đổi tên thành `test_hmac_primitive_rfc4231`.

**⚠️ Bẫy bảo mật**: không in khóa thật ra log. Ở đây là khóa thử TS 35.208 nên được in, nhưng ghi rõ điều đó trong test.
**⚠️ Bẫy dữ liệu và lỗi**: lớp 2 phải dùng hằng số viết tay. Nếu test import hằng số từ `kdf.py` thì sai ở code cũng là sai ở test, và B4/B5/B6 vẫn lọt.
**Cách test**: `& $P review\t01_mutations.py` → `Tổng: test bắt được 11/11 đột biến`.
**Xong là khi nào**: 11/11; `pytest` vẫn xanh; REVIEW_REQUEST dán output của `t01_mutations.py`.

### T01-2. Chuẩn hóa SUPI cho K_AMF ở một chỗ

**Vấn đề**: `derive_k_amf` nhận `str` hoặc `bytes` tùy ý. Truyền dạng SUPI theo SBI (`"imsi-001010000000001"`) thì ra khóa khác, không có lỗi nào. Cả `review/r1_crypto_check.py` lẫn test hiện tại đều dùng chuỗi chữ số không có tiền tố. UDM/AMF ở Story 2 sẽ cầm SUPI dạng `imsi-…` (TS 29.571).
**Sửa**: trong `kdf.py`, nếu SUPI có dạng `imsi-…` thì hoặc bỏ tiền tố, hoặc `raise ValueError`, rồi ghi rõ trong docstring lựa chọn đó cùng mục TS 33.501 A.7. Thêm test cho cả hai dạng đầu vào.
**Kiểm**: `t01_crosscheck.py` dòng cuối phải in `True` (nếu chọn bỏ tiền tố) hoặc test có `pytest.raises(ValueError)` (nếu chọn báo lỗi).
**Xong trước**: T2.2a.

---

## 4. Việc của người dùng

* `D:\git_admin_trash` vẫn còn (git dir cũ, remote `hieuvu0212/Emulation5G`). Tự xóa khi tiện.

## 5. Prompt dán sang Antigravity

```text
Đọc Emu5G/REVIEW_LOG.md, mục "Review 4: Nghiệm thu Task T0.1". Kết luận: CHƯA ĐẠT.
Milenage ĐẠT (65/65 giá trị khớp TS 35.208, 5/5 đột biến bị bắt). KDF CHƯA có test thật (0/6 đột biến bị bắt).
Chỉ sửa tests/ và emu5g/crypto/kdf.py. Không push.

1. (T01-1, chặn) Viết lại test KDF trong tests/test_t0_1_crypto.py theo 3 lớp:
   a. Khung S: so kdf(b'\x0b'*32, 0x6C, b'AB') với HMAC-SHA256 của chuỗi S viết LITERAL hex '6c41420002'.
   b. Bảng hằng số TS 33.501 (A.2 0x6A, A.4 0x6B + 128 bit cuối, A.6 0x6C, A.7 0x6D, A.8 0x69 với P0 01/02/03/04,
      A.9 0x6E + COUNT 4 byte + 0x01): mỗi derive_* == kdf(key, FC, *P)[slice], FC/P0/slice viết tay trong test,
      KHÔNG import từ kdf.py.
   c. Đóng băng 9 giá trị K_AUSF..K_RRCint đang in, ghi "đối chuẩn chéo, thay bằng Open5GS sau T0.0d".
   Đổi tên test RFC 4231 thành test_hmac_primitive_rfc4231.
   Xong khi: review/.venv/Scripts/python.exe review/t01_mutations.py in "test bắt được 11/11 đột biến".
2. (T01-2) derive_k_amf: xử lý SUPI dạng "imsi-..." (bỏ tiền tố hoặc raise ValueError), ghi docstring + mục TS 33.501 A.7,
   thêm test cho cả hai dạng.
3. (T01-3) Sửa nguồn của test "set2": đây là vector của SAGE / TS 35.207, KHÔNG phải TS 35.208 §4.3.2
   (TS 35.208 §4.3.2 giống hệt §4.3.1). Sửa cả docstring và REVIEW_REQUEST.
4. (tùy chọn, T01-4) Thêm Test Set 7..20 của TS 35.208.

Báo nghiệm thu: chạy pytest tests/ -v ; review/.venv/Scripts/python.exe review/t01_mutations.py ;
review/.venv/Scripts/python.exe review/t01_crosscheck.py. Dán output nguyên văn vào REVIEW_REQUEST.md.
Khi đạt mới commit "feat(crypto): T0.1 Milenage + KDF" (không push). Dừng chờ review.
```


---
---

# Review 5: Nghiệm thu lại Task T0.1 (sau Review 4)

Ngày: 2026-11-01. Commit `fc91662 feat(crypto): T0.1 Milenage + KDF` (local, **chưa push**: `git ls-remote` vẫn `74f19d8`). Working tree sạch, trừ 2 script mới của reviewer.

## Kết luận: **ĐẠT** Task T0.1

Milenage và KDF đều có test thật. Đã đo bằng 3 nguồn độc lập:
1. **Văn bản chuẩn**: 20/20 Test Set của TS 35.208 V4.0.0 khớp từng byte (65 giá trị cho set 1, 3–6 và 182 giá trị cho set 7–20). Set 2 của TS 35.208 trùng set 1, đã được kiểm qua set 1.
2. **Cài đặt độc lập của reviewer**: Milenage và chuỗi KDF trùng kết quả.
3. **Đột biến**: test bắt được **17/17**. Gồm 11 đột biến cũ (lần trước KDF lọt 0/6, nay 6/6) và **6 đột biến mới** mà Antigravity chưa thấy.

Còn 2 chỗ tài liệu lệch thực tế (mục 3, mức Thấp). Sửa cùng lượt với task kế tiếp; không chặn T0.2a.

---

## 1. Lệnh chạy lại (PowerShell, đứng ở `D:\InternViettel\Emu5G`)

```powershell
$env:PYTHONIOENCODING="utf-8"; $P="review\.venv\Scripts\python.exe"; $S="<scratchpad>\ts35208\35208.txt"
& $P -m pytest tests/ -q                       # 12 passed
& $P review\t01_mutations.py                   # 11/11 (bộ cũ)
& $P review\t01b_mutations_new.py              # 6/6 (bộ mới)
& $P review\t01_crosscheck.py                  # cài đặt độc lập của reviewer
& $P review\t01_vs_ts35208.py $S               # set 1..6 so với văn bản chuẩn
& $P review\t01b_sets_7_20.py $S               # set 7..20 so với văn bản chuẩn
```
`35208.txt` = `pdftotext -layout` của [TS 35.208 V4.0.0 (ETSI)](https://portal.etsi.org/new3g/TB/other/algorithms/35208-400.pdf).

---

## 2. Đã đo và xác nhận đúng

| Hạng mục | Đo | Kết quả |
|---|---|---|
| Test | `pytest tests/ -q` (venv reviewer, cài đúng `requirements.txt`) | `12 passed in 0.06s` |
| Set 1, 3, 4, 5, 6 so với chuẩn | `t01_vs_ts35208.py` | KHỚP 13/13 mỗi bộ |
| Set 7..20 so với chuẩn | `t01b_sets_7_20.py` (đọc thẳng bảng `sets_data` trong test bằng `ast`) | `tổng: 182/182 giá trị khớp văn bản chuẩn`, 14 bộ |
| Set 2 | docstring `test_milenage_ts35_208_set2` | đã ghi nguồn SAGE S3-020238 / TS 35.207 và ghi rằng §4.3.2 trùng §4.3.1 (T01-3 ✔) |
| Đột biến cũ | `t01_mutations.py` | `Tổng: test bắt được 11/11 đột biến` (B1–B6 trước đây LỌT, nay đều BẮT ĐƯỢC) |
| Đột biến mới | `t01b_mutations_new.py`: ABBA mặc định sai, COUNT little-endian, KDF đảo thứ tự tham số, K_AUSF dùng IK‖CK, RES* đổi chỗ RAND/RES, bỏ chuẩn hóa `imsi-` | `Tổng: test bắt được 6/6 đột biến` |
| Lớp a: khung S | `test_kdf_s_string_framing` | so `kdf(b'\x0b'*32, 0x6C, b'AB')` với HMAC của **literal** `6c41420002` ✔ |
| Lớp b: hằng số | `test_kdf_constants_and_hierarchy` | FC/P0/slice viết tay cho A.2, A.4, A.6, A.7, A.8 (01/02/03/04), A.9 (COUNT 4 B big-endian + 0x01); có kiểm cả gọi mặc định `derive_k_gnb(k, count=0)` lẫn `count=5` |
| Lớp c: đóng băng | cùng test | 9 giá trị K_AUSF..K_RRCint, trùng giá trị cài đặt độc lập của reviewer |
| SUPI (T01-2) | `t01_crosscheck.py` dòng cuối; `test_derive_k_amf_supi_normalization` | `K_AMF với 'imsi-…' == '001…': True`; kiểm cả `str` và `bytes` |
| RFC 4231 | `test_hmac_primitive_rfc4231` | đổi tên đúng ý nghĩa (kiểm HMAC của thư viện) |
| Script của reviewer | đếm và đọc `review/t01_mutations.py` trong commit | 11 đột biến, nội dung nguyên vẹn |
| Git | `git log`, `git ls-remote` | commit `fc91662`, không push |

---

## 3. Phải sửa (Thấp, không chặn; làm cùng lượt T0.2a)

| # | Vấn đề | Sửa | Kiểm |
|---|---|---|---|
| T01-5 | TASKS T0.1 vẫn ghi `kỳ vọng: 8 passed` và "Test Sets 2 đến 6 của TS 35.208"; thực tế là 12 test, set 1..20, và set 2 có nguồn khác | Sửa TASKS T0.1 cho khớp: 12 passed, set 1–20 của TS 35.208, set 2 lấy từ SAGE/TS 35.207, kèm 2 lệnh đột biến của reviewer | `pytest tests/test_t0_1_crypto.py -q` ra đúng con số ghi trong TASKS |
| T01-6 | Docstring `derive_k_amf` đặt trong ngoặc kép một câu "trích" TS 33.501 A.7 mà reviewer chưa đối chiếu được nguyên văn. Docstring set2 viết "mistakenly duplicated", tức là suy đoán ý định của 3GPP | Ghi là *diễn giải* (bỏ ngoặc kép), hoặc dán nguyên văn kèm số phiên bản TS. Set 2: viết "trong bản V4.0.0, §4.3.2 trùng §4.3.1" | đọc lại docstring |

Việc của người dùng: `D:\git_admin_trash` vẫn còn.

---

## 4. Prompt dán sang Antigravity

```text
Đọc Emu5G/REVIEW_LOG.md, mục "Review 5". Kết luận: T0.1 ĐẠT (20/20 Test Set TS 35.208 khớp từng byte, test bắt 17/17 đột biến).
Không push.

1. Sửa nhỏ (T01-5, T01-6), làm chung lượt với T0.2a:
   - TASKS T0.1: "kỳ vọng: 12 passed", Test Sets 1..20 của TS 35.208, set 2 lấy từ SAGE/TS 35.207;
     thêm 2 lệnh: review/.venv/Scripts/python.exe review/t01_mutations.py và review/t01b_mutations_new.py.
   - Docstring derive_k_amf: bỏ ngoặc kép (ghi là diễn giải TS 33.501 A.7) hoặc dán nguyên văn kèm phiên bản.
     Docstring set2: "trong bản V4.0.0, §4.3.2 trùng §4.3.1" thay cho "mistakenly".

2. Làm T0.2a (SimClock) đúng PLAN §8.2–§8.3, file emu5g/common/simclock.py:
   - SimClock (master, chạy ở collector): now_ms, call_at, cancel, pause, resume, advance_by; timer cùng hạn chạy theo
     thứ tự đăng ký; callback đăng ký thêm timer trong lúc advance thì vẫn chạy đúng thứ tự.
   - LocalClock (mỗi NF): chỉ tiến khi nhận TICK {t_ms}; KHÔNG tự tăng giờ; theo dõi TICK cuối bằng time.monotonic(),
     quá 3.0 s thật thì log WARNING và chuyển sang fallback (PLAN §8.3 mục 4).
   - Giao thức TICK/SEND_REQ/GRANT trên TCP 127.0.0.100:9999, khung dòng "\n"; nhịp 10 ms thật = +10 ms ảo.
   - Test (tests/test_t0_2a_simclock.py), mỗi test có số đo:
     a. pause rồi advance 10 000 ms -> now_ms không đổi, 0 timer chạy;
     b. resume, advance 10 000 ms -> timer 6000 ms chạy đúng 1 lần, tại now_ms == 6000;
     c. 3 timer 300/100/200 ms -> chạy theo thứ tự 100, 200, 300; cancel một cái thì nó không chạy;
     d. 2 TIẾN TRÌNH thật (multiprocessing hoặc subprocess) + master qua TCP loopback: cả hai đặt timer 6000 ms,
        pause >= 8 s đồng hồ thật, resume -> cả hai báo timer chạy tại ts_sim_ms == 6000, 0 lần chạy trong lúc pause;
     e. tắt master -> LocalClock in WARNING trong <= 3.5 s đồng hồ thật.
   - Không dùng asyncio.sleep/time.time cho timer 3GPP (chỉ được dùng cho nhịp TICK và đo test).

Báo nghiệm thu: pytest tests/ -v (dán nguyên văn), git log -3, git status; cập nhật README; ghi REVIEW_REQUEST.md.
Commit sau khi test xanh: "feat(clock): T0.2a SimClock + LocalClock" (không push). Dừng chờ review.
```


---
---

# Review 6: Nghiệm thu Task T0.2a (SimClock, LocalClock, TICK/SEND_REQ/GRANT)

Ngày: 2026-11-01. Commit `c94f493 feat(clock): T0.2a SimClock + LocalClock`, local, **chưa push** (`git ls-remote` vẫn trả `74f19d8`). Working tree sạch.

## Kết luận: **CHƯA ĐẠT** Task T0.2a

Các điểm chính đã đúng: pause/resume, thứ tự timer của `SimClock`, heartbeat lúc pause, watchdog 3.0 s. Hai việc sửa nhỏ của T0.1 (T01-5, T01-6) cũng đã xong. Test xanh 18/18.

Đo ngoài 6 test của Antigravity thì có 4 lỗi mức Cao/Trung bình–Cao, đều sẽ chặn Story 2 và Story 6 (timer phát lại):

1. **Kẹt khi phát lại**: callback của timer gọi `gate_send_sync` thì luôn hết hạn chờ, dù collector đã GRANT (P13).
2. **Một callback lỗi làm chết đồng hồ**, ở master lẫn ở NF. Một dòng `TICK` hỏng cũng có tác dụng tương tự (P8, P9, P12).
3. **Cổng phát bản tin không dùng được**: ở chế độ chạy thường, gửi bị chặn 10 s rồi trả `False` (P6). Ở chế độ từng bước, GRANT không tiến giờ (P5). GRANT cho A thì thả luôn cả B (P7). Collector chết thì NF không gửi được nữa (P14).
4. **Fallback không chạy timer**, và đã vào fallback thì không thoát ra được. NF khởi động sớm hơn collector quá 3 s thì kẹt fallback vĩnh viễn (P10, P11). Điều này trái SPEC §5 mục 4.

Ngoài ra, test chỉ bắt được **8/15 đột biến**.

---

## 1. Lệnh chạy lại (PowerShell, đứng ở `D:\InternViettel\Emu5G`)

```powershell
$env:PYTHONIOENCODING="utf-8"; $P="review\.venv\Scripts\python.exe"
& $P -m pytest tests/ -v -p no:cacheprovider --durations=6   # 18 passed
& $P review\t02a_probes.py 2>$null | Select-String '^\['     # 14 phép đo P1..P14 (~35 s)
& $P review\t02a_mutations.py                                # 15 đột biến D1..D15 (~4 phút)
& $P review\t01_mutations.py; & $P review\t01b_mutations_new.py   # T0.1 vẫn 11/11 và 6/6
```

---

## 2. Đã đo và xác nhận đúng

| Hạng mục | Đo | Kết quả |
|---|---|---|
| Test | `pytest tests/ -v` (venv reviewer) | `18 passed in 18.40s`; test d chạy 14.73 s, test e chạy 3.09 s |
| a. pause | đột biến D1 (bỏ kiểm pause) | test bắt được |
| c. cancel / cùng hạn ở `SimClock` | D2, D3 | bắt được cả hai |
| d. 2 tiến trình thật, pause 8.2 s | đọc test: `spawn`, TCP 127.0.0.100, mốc pause ~500 ms ảo; D5 (LocalClock tự tăng theo monotonic) | bắt được: nếu NF tự tăng giờ thì timer 6000 ms đã chạy trong lúc pause |
| Heartbeat lúc pause | D9 (TICK lặp lại không cập nhật mốc sống), D11 (master ngừng gửi TICK lúc pause) | bắt được cả hai: nếu thiếu heartbeat, NF vào fallback trong lúc pause 8 s |
| e. watchdog | D10 (ngưỡng 3.0 → 3.6 s); test yêu cầu WARNING trong khoảng 2.9–3.5 s | bắt được |
| GRANT tới đúng client | D12 (không gửi GRANT) | bắt được |
| Khung dòng `\n`, nghe 127.0.0.100:9999 | đọc `simclock.py:283-284, 387-389, 518-525` | đúng PLAN §8.3 mục 1 |
| Không dùng `asyncio.sleep`/`time.time` cho timer | `grep` | `time.sleep` chỉ có trong ticker/watchdog/retry; không có `time.time` (PLAN §8.4) |
| T01-5 | `git diff fc91662 c94f493 -- TASKS.md` | T0.1 ghi "12 passed", set 1..20, có 2 lệnh đột biến ✔ |
| T01-6 | diff `kdf.py`, `test_t0_1_crypto.py` | đã bỏ ngoặc kép, ghi là "Diễn giải"; bỏ chữ "mistakenly" ✔ |
| T0.1 không hỏng | `t01_mutations.py`, `t01b_mutations_new.py` | 11/11, 6/6 |
| File của reviewer | `diff` REVIEW_LOG.md và review/* giữa HEAD và đĩa | không bị sửa |

---

## 3. Số đo ngoài test (`review/t02a_probes.py`)

```text
[P1] 5 s thật -> sim tăng 4760 ms / thật 5000 ms, tỉ lệ 0.952
[P2] SimClock now=5000, call_at(100), advance_by(10) -> callback thấy now_ms=[100], sau đó now=5010
[P2] LocalClock now=5000, call_at(100), TICK 5010 -> callback thấy now_ms=[100]
[P3] SimClock(1000).advance_by(-500) -> now_ms=500
[P4] call_at(10), advance_by(10) -> chạy 1 lần
[P5] pause, grant(delta_ms=10) -> grant=True, now_ms 100 -> 100
[P5] pause, có timer cách 500 ms, grant() mặc định -> now_ms 100 -> 100 (PLAN: tiến tới timer gần nhất)
[P6] không pause, không ai bấm Tiếp -> gate_send_sync trả False sau 2.01 s
[P7] 2 SEND_REQ (A, B), chỉ grant A -> kết quả {'A': True, 'B': True}, còn chờ ở server: ['B']
[P8] master: 1 callback ném lỗi -> ticker còn sống=False, now_ms 60 -> 60 trong 0.5 s
[P9] NF: 1 callback ném lỗi -> luồng nhận còn sống=False, local now_ms 150 -> 150, master 860
[P10] tắt master, chờ 5 s: fallback=True, local now_ms=2084, timer +1000 ms đã chạy 0 lần
[P11] LocalClock tạo trước collector 3.3 s -> fallback=True, local now_ms=1280, master now_ms=940
[P12] gửi 'TICK 100', 'TICK abc', 'TICK 200' -> luồng nhận sống=False, local now_ms=100
[P13] callback timer gọi gate_send_sync, collector tự GRANT -> trả False sau 2.00 s (server đã nhận/grant: True)
[P14] collector đã tắt, fallback=True -> gate_send_sync trả False sau 0.00 s
```

## 4. Đột biến (`review/t02a_mutations.py`): **8/15**

```text
  [BẮT ĐƯỢC] D1 SimClock bỏ kiểm pause                        -> 1 failed in 0.22s
  [BẮT ĐƯỢC] D2 SimClock bỏ kiểm cancelled                    -> 1 failed, 2 passed in 0.21s
  [BẮT ĐƯỢC] D3 SimClock cùng hạn: đăng ký sau chạy trước     -> 1 failed, 2 passed in 0.22s
  [LỌT    ] D4 SimClock timer đúng hạn biên trễ 1 lượt       -> 6 passed in 18.14s
  [BẮT ĐƯỢC] D5 LocalClock tự tăng giờ theo monotonic         -> 1 failed, 3 passed in 14.94s
  [LỌT    ] D6 LocalClock bỏ kiểm cancelled                  -> 6 passed in 18.06s
  [LỌT    ] D7 LocalClock cùng hạn: đăng ký sau chạy trước   -> 6 passed in 18.12s
  [LỌT    ] D8 LocalClock chạy timer trễ 1 TICK              -> 6 passed in 18.13s
  [BẮT ĐƯỢC] D9 LocalClock: TICK lặp lại không tính là còn sống -> 1 failed, 3 passed in 24.55s
  [BẮT ĐƯỢC] D10 watchdog ngưỡng 3.0 -> 3.6 s                 -> 1 failed, 4 passed in 18.64s
  [BẮT ĐƯỢC] D11 master ngừng heartbeat lúc pause             -> 1 failed, 3 passed in 24.52s
  [BẮT ĐƯỢC] D12 grant không gửi GRANT                        -> 1 failed, 5 passed in 20.19s
  [LỌT    ] D13 grant bỏ qua seq_hint (luôn lấy đầu)         -> 6 passed in 18.09s
  [LỌT    ] D14 grant không tiến giờ                         -> 6 passed in 18.12s
  [LỌT    ] D15 gate_send_sync không xóa GRANT cũ            -> 6 passed in 18.09s
  Tổng: test bắt được 8/15 đột biến
```

Vì sao D8 lọt: callback gán `_now_ms = expiry` trước khi chạy. Nhờ vậy test d vẫn thấy "6000" kể cả khi timer chạy muộn một TICK (ở tick 6010). Con số "chạy tại 6000" trong test d chưa đo được timer chạy ở **TICK nào**.

---

## 5. Phải sửa (xếp theo mức nguy hiểm)

| # | Mức | Vấn đề | Nguồn | Tự kiểm lại |
|---|---|---|---|---|
| T02-1 | **Cao** | Callback timer chạy ngay trong luồng nhận TICK/GRANT của `SimClockClient` (`simclock.py:525` → `on_tick` → `callback`) và còn giữ `RLock`. Ca dùng tự nhiên là T3510/T3550/T3560 hết hạn thì phát lại qua `gate_send`. Khi đó GRANT về nhưng không ai đọc, nên luôn hết hạn chờ | SPEC Story 6 (dòng 161); PLAN §8.3 mục 2–3 | P13 phải trả `True` trong < 0.5 s |
| T02-2 | **Cao** | Ngoại lệ trong callback hoặc dòng TICK hỏng làm chết luồng: ở master (`_ticker_loop` → `advance_by`) thì giờ ảo dừng hẳn và mọi NF vào fallback sau 3 s. Ở NF (`_recv_loop`) thì đồng hồ NF đứng im, chỉ có traceback trên stderr | SPEC §5 mục 4 (NF không bị treo) | P8, P9: luồng còn sống, giờ vẫn tiến; P12: `now_ms=200` |
| T02-3 | **Cao** | Cổng phát bản tin: (a) chế độ chạy thường không có ai GRANT, mỗi bản tin chờ hết `timeout` rồi trả `False` (P6); (b) chế độ từng bước = pause (PLAN §8.4) nhưng `grant()` gọi `advance_by` vốn bỏ qua khi pause, nên `delta_ms` không có tác dụng (P5); (c) client chỉ có một `Event`/`Future` chung, `GRANT\n` không mang `seq_hint`, nên GRANT A thả cả B (P7); (d) collector chết thì `gate_send` trả `False` (P14) | PLAN §8.3 mục 3, §8.4; SPEC §5 mục 4–5 | P5, P6, P7, P14 theo bảng "Xong là khi nào" |
| T02-4 | **TB–Cao** | Fallback: (a) không có gì chạy timer khi đang fallback (`on_tick` return sớm; watchdog chỉ đổi cờ), nên NF vẫn treo chờ T3510; (b) fallback là một chiều, TICK về lại bị bỏ qua mãi; (c) watchdog đếm từ lúc tạo `LocalClock` chứ không từ TICK đầu tiên, nên NF khởi động trước collector 3.3 s thì kẹt fallback (P11) | PLAN §8.3 mục 4 ("xử lý nốt các tác vụ cục bộ"); SPEC §5 mục 4 | P10: timer chạy 1 lần; P11: `fallback=False`, local ≈ master |
| T02-5 | TB | Giờ đi lùi: timer đặt vào quá khứ khiến callback thấy `now_ms=100` trong khi đồng hồ đang ở 5000 (P2, cả hai lớp). `advance_by(-500)` kéo giờ lùi (P3). Trace sẽ có `ts_sim_ms` không đơn điệu | PLAN §8.3 mục 2 ("không NF nào được tự ý tăng") và yêu cầu trace theo thời gian | P2: thấy ≥ 5000 hoặc `ValueError`; P3: `ValueError` |
| T02-6 | TB | Test lọt 7/15 đột biến: D4, D6, D7, D8, D13, D14, D15 (mục 4). `LocalClock` không có unit test riêng nào về thứ tự, cancel hay biên | Quy tắc nghiệm thu: test phải bắt được lỗi | `t02a_mutations.py` 15/15 |
| T02-7 | Thấp | (a) Nhịp TICK chỉ đạt 0.952 so với thật (P1): `time.sleep` không bù trễ, nên T3510 = 15 s ảo mất ~15.8 s thật; (b) TASKS T0.2a vẫn ghi "kỳ vọng: 4 passed" và "pause 30 giây" (`TASKS.md:80,82`), trong khi test là 6 và 8.2 s; (c) REVIEW_REQUEST ghi commit `50c9781`, nhưng HEAD là `c94f493` (commit đã bị amend lại sau khi viết hồ sơ); (d) PLAN §8.2 viết `async def advance_by` (`PLAN.md:464`), code lại là đồng bộ | — | đọc lại; P1 ≥ 0.99 |

### Đề xuất sửa PLAN §8.3 mục 3 (reviewer chỉ đề xuất; người dùng duyệt)

PLAN hiện đang tự mâu thuẫn. §8.3 mục 3 viết: GRANT "mặc định tiến tới thời hạn của timer gần nhất đang chờ". §8.4 viết: ở chế độ từng bước "không có bất kỳ timer nào bị hết hạn ngoài ý muốn". Nếu làm theo §8.3, mỗi lần người học bấm "Tiếp" sẽ làm T3510/T3550 hết hạn và sinh bản tin phát lại mà người học không yêu cầu.

Đề xuất:
- GRANT mặc định tiến **+1 ms** và được tiến giờ cả khi đang pause.
- Nhảy tới timer kế tiếp thành một lệnh riêng do người học bấm (`advance_to_next_timer()`).
- Ở chế độ chạy thường, collector **tự GRANT ngay** khi nhận SEND_REQ. Như vậy chỉ có một đường đi, và collector vẫn thấy thứ tự gửi.

---

## 6. Hướng dẫn sửa

### T02-1. Không gọi callback trong luồng nhận
- **Vấn đề:** luồng duy nhất đọc socket lại đi chạy callback. Callback nào cần GRANT thì tự chặn chính nó.
- **File cần sửa:** `emu5g/common/simclock.py` (`SimClockClient._recv_loop`, `LocalClock.on_tick`).
- **Cách code:**
  - Luồng nhận chỉ làm hai việc: (1) với `GRANT`, đánh dấu Event/Future tương ứng; (2) với `TICK t`, đẩy `t` vào `queue.Queue`.
  - Một luồng "đồng hồ" riêng lấy TICK theo thứ tự FIFO và chạy timer: lấy danh sách timer đến hạn trong lúc giữ lock, **nhả lock**, rồi mới gọi callback.
  - Khi callback đang chờ GRANT, luồng đồng hồ dừng, tức giờ cục bộ đứng yên. Đúng ngữ nghĩa từng bước. Còn GRANT vẫn được luồng nhận xử lý.
- **Bẫy bảo mật:** không có thêm. Giữ socket chỉ nghe trên 127.0.0.100.
- **Bẫy dữ liệu và lỗi:**
  - Không đổi thứ tự timer; một luồng đồng hồ duy nhất là đủ để giữ FIFO.
  - Callback được gọi `call_at`/`cancel` (RLock không còn bị giữ lúc gọi), nên phải lấy lock lại khi sửa `_timers`.
  - `close()` phải đẩy giá trị gác (sentinel) vào hàng đợi để luồng đồng hồ thoát.
- **Cách test:** thêm test: timer gọi `gate_send_sync`, collector GRANT, kỳ vọng `True` trong < 0.5 s. Chạy P13.
- **Xong là khi nào:** P13 trả `True` trong < 0.5 s; test d và e vẫn xanh.

### T02-2. Callback lỗi và dòng hỏng không được giết luồng
- **Vấn đề:** P8, P9, P12.
- **File cần sửa:** `simclock.py` (`SimClock.advance_by`, luồng đồng hồ mới của T02-1, `_recv_loop`, `_client_handler`, `_ticker_loop`).
- **Cách code:**
  - Bọc từng lần gọi callback trong `try/except Exception`, gọi `logger.exception("timer %s lỗi", handle)` rồi chạy tiếp các timer còn lại.
  - Khi parse dòng: `int()` lỗi thì `logger.warning` kèm 80 byte đầu của dòng, rồi bỏ dòng đó.
  - Ticker: bọc cả thân vòng lặp để luồng không chết.
- **Bẫy bảo mật:**
  - Giới hạn độ dài dòng (ví dụ 1024 byte). Vượt thì đóng kết nối, để `buf` không phình mãi khi bên kia không gửi `\n`.
  - Không log nguyên dòng dài.
- **Bẫy dữ liệu và lỗi:**
  - Không nuốt `KeyboardInterrupt`/`SystemExit` (chỉ bắt `Exception`).
  - Sau khi callback lỗi, `_now_ms` vẫn phải tới `target`.
- **Cách test:** test callback ném `RuntimeError`, kỳ vọng timer kế tiếp vẫn chạy và `now_ms` tới `target`. Test client nhận `TICK abc`, kỳ vọng vẫn nhận `TICK 200`.
- **Xong là khi nào:** P8 và P9 báo luồng còn sống và giờ tăng; P12 báo `now_ms=200`.

### T02-3. Cổng phát bản tin dùng được ở cả hai chế độ
- **Vấn đề:** P5, P6, P7, P14.
- **File cần sửa:** `simclock.py` (`SimClockServer`, `SimClockClient`). Nếu người dùng duyệt đề xuất ở mục 5 thì sửa thêm PLAN §8.3 mục 3.
- **Cách code:**
  - Server có cờ `step_mode`. Khi `step_mode=False`, nhận `SEND_REQ h` thì gửi ngay `GRANT h\n`.
  - Khi `step_mode=True`, xếp hàng chờ. `grant(h, delta_ms=1)` gửi `GRANT h\n` rồi gọi `SimClock.step(delta_ms)`; hàm này tiến giờ **bỏ qua cờ pause** và chạy timer đến hạn.
  - Client: `dict[hint] -> Event/Future`. Hint trùng với một yêu cầu đang chờ thì tự thêm số thứ tự.
  - Khi `LocalClock` đang fallback hoặc socket đã đóng, `gate_send` trả `True` ngay (không còn cổng), log WARNING một lần.
- **Bẫy bảo mật:** `seq_hint` đi thẳng vào giao thức dòng. Hint chứa `\n` có thể chèn dòng `GRANT` giả, nên từ chối (`ValueError`) mọi hint có ký tự điều khiển hoặc khoảng trắng, hoặc chỉ cho phép `[A-Za-z0-9_.-]{1,64}`.
- **Bẫy dữ liệu và lỗi:**
  - `GRANT` không kèm hint (bản cũ) thì từ chối hoặc log.
  - Hàng chờ server phải bỏ các yêu cầu của client đã ngắt.
  - `grant()` không được giữ `_req_lock` trong lúc chạy callback timer, để tránh kẹt khi callback lại gửi SEND_REQ.
- **Cách test:**
  - Chạy thường: `gate_send_sync` trả `True` trong < 0.1 s.
  - Từng bước: `grant(delta_ms=10)` làm `now_ms` +10 dù đang pause.
  - Hai yêu cầu A, B; grant B thì A vẫn chờ.
  - Hai lần `gate_send_sync` liên tiếp thì lần 2 phải chặn.
  - Collector chết thì trả `True`.
- **Xong là khi nào:** P5 (+10 và +1), P6 (`True` < 0.1 s), P7 (`B` = `False` sau timeout, server còn `['B']`), P14 (`True`); D13, D14, D15 bị bắt.

### T02-4. Fallback phải chạy timer, phải đồng bộ lại được, và không đếm trước TICK đầu
- **Vấn đề:** P10, P11.
- **File cần sửa:** `simclock.py` (`LocalClock`).
- **Cách code:**
  - Watchdog chỉ "vũ trang" sau TICK đầu tiên (`_synced=True`). Trước đó nó không tính quá hạn.
  - Khi fallback: cứ mỗi 10 ms, luồng đồng hồ chạy các timer có hạn ≤ `now_ms()` (giờ monotonic).
  - Khi TICK về lại trong lúc fallback: nếu `t_ms ≥ now_ms()` cục bộ thì thoát fallback, log INFO, đặt `_now_ms = t_ms`. Nếu nhỏ hơn thì ở lại fallback, log WARNING, để giữ giờ đơn điệu.
- **Bẫy bảo mật:** không có.
- **Bẫy dữ liệu và lỗi:**
  - Giờ không được đi lùi khi chuyển qua lại giữa hai chế độ.
  - `call_at` trước TICK đầu tiên phải được định nghĩa rõ: hoặc báo lỗi, hoặc dùng `call_later(delay_ms)` tính từ TICK đầu.
  - Lưu ý: master đã chạy từ trước, nên `now_ms()=0` của NF lúc chưa đồng bộ là giá trị sai.
- **Cách test:** đặt timer +1000 ms, tắt master, đợi 5 s, kỳ vọng timer chạy 1 lần. Tạo `LocalClock`, đợi 3.3 s, rồi mới bật master, kỳ vọng `fallback=False`. Tắt master rồi bật lại, kỳ vọng thoát fallback.
- **Xong là khi nào:** P10 báo timer chạy 1 lần; P11 báo `fallback=False` và local cách master không quá 50 ms.

### T02-5. Giờ đơn điệu
- **File cần sửa:** `simclock.py` (`SimClock.advance_by`, `LocalClock.on_tick`, `call_at`).
- **Cách code:**
  - Trong callback: `_now_ms = max(_now_ms, expiry)`.
  - `call_at(t < now)` thì báo `ValueError`; thêm `call_later(delay_ms, cb)` (NF nên dùng hàm này).
  - `advance_by(delta < 0)` thì báo `ValueError`.
- **Bẫy dữ liệu và lỗi:** `call_at(t == now)` vẫn hợp lệ; timer đó chạy ở lượt advance/TICK kế tiếp.
- **Cách test:** P2 và P3 thành unit test.
- **Xong là khi nào:** P2 báo `ValueError` hoặc thấy ≥ 5000; P3 báo `ValueError`.

### T02-6. Test phải giết các đột biến lọt
- **File cần sửa:** `tests/test_t0_2a_simclock.py`. **Không sửa** `review/*`.
- **Cách code** (thêm unit test, không cần socket, gọi `on_tick` trực tiếp):
  - D4: `call_at(10000)` rồi `advance_by(10000)`, kỳ vọng `[10000]`.
  - D8: `on_tick(5990)` → 0 lần chạy; `on_tick(6000)` → 1 lần.
  - D6: `LocalClock` cancel.
  - D7: `LocalClock` có 3 timer cùng hạn, kỳ vọng chạy theo thứ tự đăng ký.
  - D13, D14, D15: theo T02-3.
- **Bẫy dữ liệu và lỗi:** test gọi `on_tick` trực tiếp phải `close()` `LocalClock` để dừng watchdog. Dùng `timeout_s` lớn để watchdog không bắn trong lúc test.
- **Xong là khi nào:** `review/t02a_mutations.py` ra **15/15**. Nếu đổi tên `_pending_requests`, `_ticker_thread`, `_recv_thread` hoặc các chuỗi mà đột biến dò tìm, thì ghi vào REVIEW_REQUEST để reviewer cập nhật script. Antigravity không tự sửa script của reviewer.

### T02-7. Thấp
- Ticker bù trễ: tính `next_deadline += interval` theo mốc tuyệt đối và sleep tới mốc. Không sleep cố định. Xong khi P1 đạt ≥ 0.99.
- TASKS T0.2a: ghi đúng số test, pause ≥ 8 s, kèm lý do (8 s > 2 lần ngưỡng watchdog 3 s), cùng lệnh `t02a_probes.py` và `t02a_mutations.py`.
- REVIEW_REQUEST: ghi hash **sau** lần amend cuối, hoặc đừng amend sau khi đã viết hồ sơ.
- PLAN §8.2: sửa đoạn mẫu `advance_by` cho khớp code (đồng bộ). Đây là đề xuất.

---

## 7. Prompt dán sang Antigravity

```text
Đọc Emu5G/REVIEW_LOG.md, mục "Review 6". Kết luận: T0.2a CHƯA ĐẠT. Test xanh 18/18 nhưng đo ngoài test có 4 lỗi Cao/TB-Cao
và test chỉ bắt 8/15 đột biến (review/t02a_mutations.py). Không push, không sửa file trong review/.

Sửa trong emu5g/common/simclock.py + tests/test_t0_2a_simclock.py (hướng dẫn chi tiết ở Review 6 mục 6):
T02-1 Callback timer không được chạy trong luồng nhận socket: luồng nhận chỉ xử lý GRANT và đẩy TICK vào queue;
      một luồng đồng hồ riêng chạy timer, gọi callback khi KHÔNG giữ lock. (Hiện timer gọi gate_send_sync luôn timeout.)
T02-2 try/except quanh mọi callback và parse dòng (log rồi chạy tiếp); giới hạn dòng 1024 byte. Ticker/recv không được chết.
T02-3 Cổng phát: step_mode=False -> server GRANT ngay; step_mode=True -> grant(h, delta_ms=1) gửi "GRANT h\n" và
      SimClock.step(delta_ms) tiến giờ kể cả khi pause; client chờ theo từng hint (dict), không dùng 1 Event chung;
      hint chỉ [A-Za-z0-9_.-]{1,64}; fallback/socket đóng -> gate_send trả True ngay.
      PLAN §8.3 mục 3 mâu thuẫn §8.4 ("tiến tới timer gần nhất" làm mỗi lần bấm Tiếp đều hết hạn T3510):
      đề xuất GRANT mặc định +1 ms, thêm lệnh riêng advance_to_next_timer(). Chỉ sửa PLAN nếu người dùng đồng ý.
T02-4 Fallback: watchdog chỉ tính sau TICK đầu tiên; trong fallback vẫn chạy timer theo monotonic; TICK về lại với
      t >= giờ cục bộ thì thoát fallback (log INFO).
T02-5 Giờ đơn điệu: _now_ms = max(_now_ms, expiry); call_at(t < now) và advance_by(<0) -> ValueError; thêm call_later(delay_ms, cb).
T02-6 Thêm unit test giết D4, D6, D7, D8, D13, D14, D15 (LocalClock gọi on_tick trực tiếp, không cần socket).
T02-7 Ticker bù trễ theo mốc tuyệt đối (tỉ lệ >= 0.99); TASKS T0.2a ghi đúng số test, pause >= 8 s, thêm 2 lệnh review;
      PLAN §8.2 đoạn mẫu advance_by sửa thành đồng bộ (đề xuất); REVIEW_REQUEST ghi hash sau lần amend cuối.

Xong là khi:
  review/.venv/Scripts/python.exe review/t02a_mutations.py  -> 15/15
  review/.venv/Scripts/python.exe review/t02a_probes.py     -> P5 now +10 và +1; P6 True < 0.1 s; P7 B=False, server còn ['B'];
      P8/P9 luồng sống, giờ tăng; P10 timer chạy 1 lần; P11 fallback=False; P12 now_ms=200; P13 True < 0.5 s; P14 True;
      P2/P3 ValueError (hoặc P2 thấy >= 5000); P1 tỉ lệ >= 0.99.
  Nếu đổi tên thuộc tính mà probe/đột biến dùng (_pending_requests, _ticker_thread, _recv_thread...) thì ghi rõ trong
  REVIEW_REQUEST để reviewer cập nhật script.
Báo nghiệm thu: pytest tests/ -v (dán nguyên văn), 2 script trên (dán nguyên văn), git log -3, git status; README; REVIEW_REQUEST.md.
Commit MỚI (không amend): "fix(clock): T0.2a theo Review 6" (không push). Dừng chờ review.
```


---
---

# Review 7: Nghiệm thu lại Task T0.2a (sau Review 6)

Ngày: 2026-11-01. Commit `51ba646 fix(clock): T0.2a theo Review 6` là commit mới, không amend, chưa push (`git ls-remote` vẫn `74f19d8`). Working tree sạch, trừ 2 script mới của reviewer.

## Kết luận: **CHƯA ĐẠT**, nhưng đã gần đạt

**Phần đã sửa đúng (đã đo lại):**
- Cả 14 phép đo P1–P14 của Review 6 đều đạt.
- 15/15 đột biến cũ bị bắt.
- 28/28 test xanh.

**Phần còn thiếu:** đo các đường code **mới** viết thêm thì thấy:
1. **API `await gate_send` (là API mà PLAN §8.3 mục 3 bảo NF dùng) vẫn còn lỗi "GRANT A thả cả B"** (P15). Bản sync đã được sửa; bản async thì chưa.
2. **Hint rỗng (giá trị mặc định) và hint trùng** vẫn dùng chung một Event, nên được thả nhầm hoặc treo đến hết thời gian chờ (P16, P17).
3. **`grant()` gặp callback ném lỗi**: ngoại lệ lan ra ngoài, và đồng hồ **thoát pause luôn**, nên chế độ từng bước bị hỏng (P19).
4. **Test chỉ bắt 3/14 đột biến mới**: các phần sửa của T02-2, T02-4, T02-7 và phần lớn T02-3 không có test bảo vệ. Hiện chỉ có script của reviewer đo chúng. Lần sửa sau làm hỏng lại thì `pytest` vẫn xanh.

Ngoài ra còn 3 điểm mức Trung bình (P18, P20, P21) và vài chỗ lệch tài liệu.

---

## 1. Lệnh chạy lại (PowerShell, đứng ở `D:\InternViettel\Emu5G`)

```powershell
$env:PYTHONIOENCODING="utf-8"; $P="review\.venv\Scripts\python.exe"
& $P -m pytest tests/ -q -p no:cacheprovider                    # 28 passed
& $P review\t02a_probes.py 2>$null | Select-String '^\['        # P1..P14 (Review 6)
& $P review\t02b_probes_new.py 2>&1 | Select-String '^\['       # P15..P21 (mới, ~15 s)
& $P review\t02a_mutations.py                                   # D1..D15 (Review 6)
& $P review\t02b_mutations_new.py                               # E1..E14 (mới, ~4.5 phút)
```

Hai bộ đột biến chạy **lần lượt**, không chạy song song, để tránh sai số thời gian trong test d và test e.

---

## 2. Đã đo và xác nhận đúng

| Hạng mục | Đo | Kết quả |
|---|---|---|
| Test | `pytest tests/ -q` | `28 passed in 18.79s` (12 của T0.1 + 16 của T0.2a) |
| Phép đo Review 6 | `t02a_probes.py` | đạt cả 14: P1 tỉ lệ 0.998; P2 thấy 5000; P3 giữ 1000; P5 +10 và +1; P6 `True` sau 0.00 s; P7 A=True, B=False, server còn `['B']`; P8, P9 luồng sống, giờ tăng; P10 timer fallback chạy 1 lần; P11 `fallback=False`, local 1020 = master 1020; P12 `now_ms=200`; P13 `True` sau 0.00 s; P14 `True` |
| Đột biến Review 6 | `t02a_mutations.py` | `Tổng: test bắt được 15/15 đột biến` |
| T02-1 (luồng dispatch) | E1 (đưa `on_tick` về lại luồng nhận) | test bắt được |
| T02-3 tự GRANT | E6 (chế độ thường không tự GRANT) | bắt được |
| T02-3 giữ pause sau grant | E8 | bắt được |
| PLAN §8.2 | diff | `advance_by` đã là hàm đồng bộ |
| TASKS T0.2a | diff | đã ghi pause ≥ 8 s kèm lý do, và 2 lệnh của reviewer |
| Không amend | `git reflog` | `51ba646 commit:` là commit mới |
| Script của reviewer | đọc `review/t02a_*.py` trong commit | vẫn nguyên nội dung reviewer viết (nhãn P5 cũ vẫn còn) |

---

## 3. Số đo mới (`review/t02b_probes_new.py`)

```text
[P15] async gate_send A, B; chỉ grant A -> A=True, B=True, server còn chờ ['B']
[P16] 2 yêu cầu cùng hint 'A', grant 'A' 2 lần -> kết quả [False, True]
[P17] hint rỗng + hint X, chỉ grant X -> {'X': True, 'rong': True}, server còn chờ ["''"]
[P18] callback chờ GRANT 1.5 s -> now_ms() ở luồng khác bị chặn 1.50 s
[P19] grant chạy callback lỗi -> ngoại lệ ra ngoài: RuntimeError; is_paused=False; now_ms 11 -> 311 sau 0.3 s
[P20] TICK 100, im 3.6 s (fallback=True), rồi TICK 110,120 -> fallback=True, local now_ms=882
[P21] master ở 3510 ms; call_later(1000) trước TICK đầu -> chạy sau 0.00 s thật (kỳ vọng ~1.0)
```

Ghi chú về P21: con số "3510 ms" là giờ của master tại lúc in kết quả. Lúc gọi `call_later`, master đang ở khoảng 2000 ms.

Giải thích từng dòng, đối chiếu code:
- **P15**: `_recv_loop` (`simclock.py:683-686`) gặp **bất kỳ** `GRANT` nào cũng resolve `_async_grant_fut`, tức future của lần gọi `gate_send` gần nhất (B).
- **P16**: `_pending_grants[seq_hint] = ev` (`:702`) ghi đè Event của yêu cầu A thứ nhất. Đến `finally` (`:722`) thì xóa luôn key. Kết quả: một yêu cầu chờ đến hết thời gian rồi trả `False`, dù server đã GRANT đủ 2 lần.
- **P17**: hint rỗng thì chờ trên `_grant_event` chung, mà `_grant_event.set()` (`:682`) chạy với mọi GRANT.
- **P18**: `on_tick` gọi callback trong khi vẫn giữ `self._lock` (`:283-304`).
  - Đo được: `now_ms()` và `is_fallback_mode()` ở luồng khác bị chặn suốt thời gian callback chờ GRANT. Một `gate_send` khác từ luồng chính của NF cũng bị chặn ngay ở dòng `:692`.
  - **Suy ra từ code, chưa đo**: watchdog cũng bị chặn. Vì vậy nếu collector chết trong lúc callback đang chờ, fallback chỉ bật sau khi `gate_send` hết hạn chờ (10 s), và lúc đó `gate_send` trả `False`.
- **P19**: `grant()` (`:438-442`) sửa thẳng `clock._paused` mà không có `try/finally` và không giữ lock của clock. Ngoài ra nó gọi callback trong khi vẫn giữ `_req_lock`.
- **P20**: điều kiện thoát fallback là `t_ms >= self.now_ms()` (`:285`). Khi collector chỉ "đứng hình" (ticker bị chặn) thì giờ master cũng đứng theo, nên TICK về sau luôn nhỏ hơn giờ fallback cục bộ. Hệ quả: NF **không bao giờ** đồng bộ lại, và không có log nào báo việc này.
- **P21**: trước TICK đầu tiên, `now_ms()=0`, nên `call_later(1000)` ra hạn 1000, trong khi master đã ở khoảng 2000. Timer chạy ngay ở TICK đầu tiên.

## 4. Đột biến mới (`review/t02b_mutations_new.py`): **3/14**

```text
  [BẮT ĐƯỢC] E1 T02-1 bỏ luồng dispatch: on_tick chạy trong luồng nhận  -> 1 failed, 14 passed in 19.25s
  [LỌT    ] E2 T02-2 LocalClock không bắt lỗi callback                 -> 16 passed in 18.75s
  [LỌT    ] E3 T02-2 ticker master không bắt lỗi                       -> 16 passed in 18.79s
  [LỌT    ] E4 T02-2 TICK hỏng làm chết luồng nhận                     -> 16 passed in 18.72s
  [LỌT    ] E5 T02-2 bỏ giới hạn 1024 byte phía client                 -> 16 passed in 18.76s
  [BẮT ĐƯỢC] E6 T02-3 chế độ thường không tự GRANT                      -> 1 failed, 14 passed in 19.32s
  [LỌT    ] E7 T02-3 tự GRANT bỏ qua step_mode                         -> 16 passed in 18.91s
  [BẮT ĐƯỢC] E8 T02-3 grant không khôi phục pause                       -> 1 failed, 13 passed in 18.11s
  [LỌT    ] E9 T02-3 bỏ kiểm regex seq_hint (sync)                     -> 16 passed in 18.78s
  [LỌT    ] E10 T02-3 fallback không bỏ qua cổng (sync)                -> 16 passed in 18.76s
  [LỌT    ] E11 T02-4 watchdog vũ trang ngay khi tạo                   -> 16 passed in 18.70s
  [LỌT    ] E12 T02-4 fallback không chạy timer                        -> 16 passed in 18.70s
  [LỌT    ] E13 T02-4 không bao giờ thoát fallback                     -> 16 passed in 18.70s
  [LỌT    ] E14 T02-7 ticker không bù trễ (sleep cố định)              -> 16 passed in 19.11s
  Tổng: test bắt được 3/14 đột biến
```

`step_mode=True` và `advance_to_next_timer()` không có test nào gọi tới (`grep` trong `tests/` ra 0 dòng).

---

## 5. Phải sửa (xếp theo mức nguy hiểm)

| # | Mức | Vấn đề | Nguồn | Tự kiểm lại |
|---|---|---|---|---|
| T02-8 | **Cao** | `await gate_send`: GRANT A thả cả B (P15). Hint rỗng hoặc hint trùng thì thả nhầm hoặc treo (P16, P17). Đây là phần còn sót của T02-3(c) | PLAN §8.3 mục 3 ("`await gate_send(seq_hint)`", "cho đúng yêu cầu đang chờ"); SPEC §5 mục 5 | P15: A=True, B=False; P16: `[True, True]`; P17: `rong=False` |
| T02-9 | **TB–Cao** | `grant()` gặp callback lỗi: ngoại lệ lan ra ngoài, và đồng hồ thoát pause (P19). Nó sửa `_paused` khi không giữ lock (có thể đua với ticker), và gọi callback trong khi giữ `_req_lock` | PLAN §8.4 ("chế độ từng bước, đồng hồ ảo bị tạm dừng hoàn toàn") | P19: không ngoại lệ, `is_paused=True`, `now_ms` không đổi sau 0.3 s |
| T02-10 | **TB** | Test chỉ bắt 3/14 đột biến mới (mục 4). Các phần sửa T02-2, T02-4, T02-7 và `step_mode` không có test bảo vệ | Quy tắc nghiệm thu: phần sửa phải có test | `t02b_mutations_new.py` ra 14/14 |
| T02-11 | TB | Callback timer chạy trong khi giữ lock của `LocalClock`. Callback chờ GRANT thì `now_ms()`, `is_fallback_mode()`, mọi `gate_send` khác và cả watchdog đều bị chặn (P18). T02-1 đã yêu cầu "gọi callback khi KHÔNG giữ lock" | Review 6 T02-1 | P18: chặn < 0.05 s |
| T02-12 | TB | Fallback gần như không bao giờ thoát được trong thực tế (P20), và cũng không có log | PLAN §8.3 mục 4 (bản mới: "tự động thoát fallback và tái đồng bộ") | P20: `fallback=False` sau TICK 110, giờ cục bộ không đi lùi |
| T02-13 | TB–Thấp | `call_later`/`call_at` trước TICK đầu tiên dùng gốc 0, sai so với giờ master (P21) | Review 6 T02-4 (Bẫy dữ liệu) | P21: báo lỗi rõ ràng, hoặc chạy sau ~1.0 s |
| T02-14 | Thấp | (a) TASKS T0.2a ghi "kỳ vọng: 15 passed", thực tế file có **16** test; (b) docstring `simclock.py:4` dẫn "SPEC.md §5.4: Simulation Time…" nhưng SPEC không có mục này (ý đúng là SPEC §5 mục 4, "NF tắt đột ngột"); (c) PLAN §8.3 mục 3 đã sửa theo đề xuất của Review 6, nhưng **reviewer không thấy người dùng xác nhận** (câu hỏi ở cuối Review 6 chưa có trả lời trong phiên này). Người dùng cần xác nhận, nếu không thì phải trả về bản cũ | — | đọc lại |

---

## 6. Hướng dẫn sửa

### T02-8. Gom cổng phát về một bảng chờ theo id duy nhất
- **Vấn đề:** P15, P16, P17.
- **File cần sửa:** `emu5g/common/simclock.py` (`SimClockClient`).
- **Cách code:**
  - Mỗi lần gọi `gate_send` hoặc `gate_send_sync` tự sinh một id duy nhất, ví dụ `f"{seq_hint or 'req'}.{n}"` với `n = next(itertools.count())`, rồi gửi `SEND_REQ <id>`. Collector vẫn thấy `seq_hint` để hiển thị.
  - Dùng **một** bảng `dict[id] -> waiter`, trong đó waiter là `threading.Event` hoặc `(loop, Future)`.
  - `GRANT <id>` chỉ đánh thức đúng waiter của id đó. Bỏ hẳn `_grant_event` và `_async_grant_fut`.
  - Nhánh `"" in _pending_grants` ở dòng `:674` là code chết, xóa đi.
- **Bẫy bảo mật:** id vẫn phải khớp `^[A-Za-z0-9_.-]{1,64}$`. Phần đuôi `.n` phải được tính vào giới hạn 64 ký tự.
- **Bẫy dữ liệu và lỗi:**
  - Server có thể đang chạy với client cũ gửi `GRANT` trần (không kèm id). Bản client mới thì bỏ qua dòng đó và log WARNING.
  - Waiter phải được xóa trong `finally`, kể cả khi hết thời gian chờ.
  - Future phải được set qua `loop.call_soon_threadsafe` của **đúng loop đã tạo ra nó** (lưu loop vào waiter, đừng dùng `self._async_loop` chung).
- **Cách test:**
  - async A, B: grant A thì B vẫn chờ.
  - 2 yêu cầu cùng hint, grant 2 lần: cả hai `True`.
  - hint rỗng + hint X, grant X: hint rỗng vẫn chờ.
  - Dùng `server.step_mode=True` thay cho `pause()`.
- **Xong là khi nào:** P15 `A=True, B=False`; P16 `[True, True]`; P17 `X=True, rong=False`.

### T02-9. `grant()` an toàn
- **Vấn đề:** P19.
- **File cần sửa:** `simclock.py` (`SimClockServer.grant`, `SimClock.advance_by`).
- **Cách code:**
  - Trong `_req_lock`, chỉ lấy yêu cầu ra khỏi hàng đợi. Sau đó **nhả lock** rồi mới gửi `GRANT` và gọi `self.clock.step(delta_ms)`. `step` đã giữ lock của clock và có `try/finally`.
  - Trong `SimClock.advance_by`, bọc từng callback bằng `try/except Exception: logger.exception(...)`, giống `LocalClock`.
  - Không đụng `clock._paused` từ bên ngoài lớp `SimClock`.
- **Bẫy bảo mật:** không có.
- **Bẫy dữ liệu và lỗi:**
  - Sau khi callback lỗi, `_now_ms` vẫn phải tới `target`, và các timer còn lại vẫn chạy.
  - Đột biến D14 hiện dò chuỗi `if delta_ms > 0:\n self.clock.advance_by(delta_ms)`. Nếu đổi sang `step()` thì ghi rõ trong REVIEW_REQUEST, reviewer sẽ cập nhật script.
- **Cách test:** đặt `call_later(1, boom)`, ở chế độ từng bước gọi `grant(delta_ms=5)`. Kỳ vọng: không có ngoại lệ, `now_ms` +5, `is_paused()` vẫn `True`, và sau 0.3 s `now_ms` không đổi.
- **Xong là khi nào:** P19 đạt như cột "Tự kiểm lại".

### T02-10. Test bảo vệ các phần đã sửa
- **File cần sửa:** `tests/test_t0_2a_simclock.py`. Không sửa `review/*`.
- **Cách code** (mỗi test giết một đột biến; ưu tiên gọi trực tiếp `on_tick` hoặc dùng socket giả để test nhanh):
  - E2: callback ném lỗi, timer kế tiếp vẫn chạy.
  - E3: `SimClockServer` có callback lỗi, sau 0.3 s giờ vẫn tăng.
  - E4: socket giả gửi `TICK abc` rồi `TICK 200`, kỳ vọng `now_ms==200`.
  - E5: gửi 2000 byte không có `\n`, kỳ vọng client ngắt kết nối và log WARNING.
  - E7: `step_mode=True` mà không pause thì vẫn xếp hàng chờ.
  - E9: hint `"a\nGRANT"` phải báo `ValueError`.
  - E10: đặt fallback (gọi `_trigger_fallback()`), `gate_send_sync` trả `True` và không gửi gì.
  - E11: `LocalClock` không nhận TICK nào trong 3.5 s thì `fallback=False`.
  - E12: đang fallback, timer +200 ms chạy trong ≤ 0.5 s.
  - E13: thoát fallback theo T02-12.
  - E14: chạy server 3 s, tỉ lệ giờ ảo/giờ thật ≥ 0.98.
- **Bẫy dữ liệu và lỗi:**
  - Để test chạy nhanh, cho `LocalClock(timeout_s=…)` nhận giá trị nhỏ (ví dụ 0.3 s). Riêng test e vẫn giữ 3.0 s đúng chuẩn.
  - Test tỉ lệ nhịp phải có biên an toàn cho máy bận (≥ 0.98, không phải ≥ 0.99).
- **Xong là khi nào:** `t02b_mutations_new.py` ra **14/14**, `t02a_mutations.py` vẫn 15/15, và tổng thời gian `pytest` < 40 s.

### T02-11. Callback không giữ lock
- **File cần sửa:** `simclock.py` (`LocalClock.on_tick`, `_watchdog_loop`).
- **Cách code:** viết hàm `_pop_due(target)`. Hàm này lấy (trong lock) timer đầu tiên đã đến hạn, đặt `_now_ms = max(_now_ms, expiry)`, rồi trả timer ra. Vòng lặp bên ngoài gọi callback khi **không** giữ lock, rồi lặp lại cho tới khi hết timer đến hạn. Cuối cùng, trong lock, đặt `_now_ms = max(_now_ms, target)`. Cả `on_tick` lẫn nhánh fallback đều dùng hàm này.
- **Bẫy dữ liệu và lỗi:**
  - Fallback được chạy timer từ watchdog, còn chế độ thường thì từ luồng dispatch. Hai luồng có thể cùng chạy timer, nên cần một `_fire_lock` riêng (khác `_lock`) để chỉ một luồng được chạy timer tại một thời điểm.
  - Thứ tự timer cùng hạn vẫn theo `seq` (D7 phải vẫn bị bắt).
- **Cách test:** P18 thành test: callback chờ GRANT 1 s, luồng khác gọi `now_ms()` phải xong trong < 0.05 s.
- **Xong là khi nào:** P18 < 0.05 s; D6, D7, D8, E1, E2 vẫn bị bắt.

### T02-12. Thoát fallback mà giờ không đi lùi
- **File cần sửa:** `simclock.py` (`LocalClock.on_tick`).
- **Cách code:**
  - Khi đang fallback mà nhận TICK trên kết nối còn sống: thoát fallback, đặt `_now_ms = max(now_ms_fallback, t_ms)` và log INFO kèm hai giá trị đó.
  - Các TICK sau có `t_ms ≤ _now_ms` thì giữ nguyên giờ, không đi lùi. Giờ cục bộ "đợi" master đuổi kịp.
  - Nếu `t_ms` nhỏ hơn thì log WARNING một lần, ghi độ lệch (ms).
- **Bẫy dữ liệu và lỗi:** độ lệch này phải hiện được trong trace sau này (ghi vào log là đủ cho T0.2a).
- **Cách test:** socket giả gửi `TICK 100`, im 0.4 s (với `timeout_s=0.3`), rồi gửi `TICK 110`. Kỳ vọng `fallback=False`, `now_ms` ≥ giá trị trước đó, có log INFO.
- **Xong là khi nào:** P20 cho `fallback=False`, và giờ cục bộ không giảm.

### T02-13. Timer trước khi đồng bộ
- **Cách code:** khi `_synced=False`, `call_at`/`call_later` báo `RuntimeError("LocalClock chưa nhận TICK đầu tiên")`. Hoặc: ghi lại `delay_ms` và chỉ tính hạn khi nhận TICK đầu tiên. Chọn một cách và ghi vào docstring.
- **Bẫy dữ liệu và lỗi:** test cũ nào đang gọi `call_at` trực tiếp trên `LocalClock` mới tạo (D6, D7, D8) thì phải gọi `on_tick(0)` trước.
- **Xong là khi nào:** P21 báo lỗi rõ ràng, hoặc timer chạy sau khoảng 1.0 s.

### T02-14. Tài liệu
- TASKS T0.2a: "kỳ vọng: N passed", với N là số đếm thật. Thêm 2 lệnh `t02b_*`.
- Docstring `simclock.py:4`: đổi thành "SPEC.md §5 mục 4 (NF tắt đột ngột)".
- PLAN §8.3 mục 3: giữ bản đã sửa **chỉ khi** người dùng xác nhận; nếu không thì trả về bản cũ.

---

## 7. Prompt dán sang Antigravity

```text
Đọc Emu5G/REVIEW_LOG.md, mục "Review 7". Kết luận: T0.2a CHƯA ĐẠT nhưng gần đạt: P1..P14 đạt, 15/15 đột biến cũ bắt được,
28 passed. Còn lỗi ở đường code mới, và test chỉ bắt 3/14 đột biến mới (review/t02b_mutations_new.py).
Không push, không sửa file trong review/.

Sửa trong emu5g/common/simclock.py + tests/test_t0_2a_simclock.py (chi tiết ở Review 7 mục 6):
T02-8  (Cao) Cổng phát: mỗi lần gate_send/gate_send_sync tự sinh id duy nhất (hint.n), một dict id -> waiter
       (Event hoặc (loop, Future)); GRANT <id> chỉ thả đúng waiter đó. Bỏ _grant_event và _async_grant_fut.
       Hiện await gate_send: GRANT A thả cả B (P15); hint trùng (P16) và hint rỗng (P17) cũng sai.
T02-9  grant(): lấy yêu cầu ra trong _req_lock, nhả lock rồi mới gửi GRANT và gọi clock.step(delta_ms);
       không sửa clock._paused từ ngoài; SimClock.advance_by bọc try/except từng callback.
       (Hiện callback lỗi làm grant() ném ra ngoài và đồng hồ thoát pause, P19.)
T02-10 Thêm test giết E2..E5, E7, E9..E14 (danh sách ở mục 6); timeout_s nhỏ cho test nhanh; pytest < 40 s.
T02-11 LocalClock gọi callback khi KHÔNG giữ _lock (_pop_due + _fire_lock riêng); P18 < 0.05 s.
T02-12 Đang fallback mà nhận TICK: thoát fallback, _now_ms = max(giờ fallback, t_ms), log INFO; không đi lùi (P20).
T02-13 call_at/call_later trước TICK đầu: RuntimeError, hoặc hoãn tính hạn tới TICK đầu (P21). Ghi vào docstring.
T02-14 TASKS T0.2a ghi đúng số test (hiện file có 16, TASKS ghi 15) + 2 lệnh t02b_*; docstring simclock.py:4 đổi
       "SPEC §5.4" thành "SPEC §5 mục 4". PLAN §8.3 mục 3: chỉ giữ bản mới nếu người dùng xác nhận.

Xong là khi:
  review/.venv/Scripts/python.exe review/t02b_mutations_new.py -> 14/14 ; review/t02a_mutations.py -> 15/15
  review/.venv/Scripts/python.exe review/t02b_probes_new.py    -> P15 A=True,B=False; P16 [True, True]; P17 rong=False;
      P18 < 0.05 s; P19 không ngoại lệ, is_paused=True, now_ms đứng yên; P20 fallback=False; P21 lỗi rõ hoặc ~1.0 s
  review/.venv/Scripts/python.exe review/t02a_probes.py        -> P1..P14 vẫn đạt
  Đổi chuỗi mà đột biến dò (vd. D14 khi chuyển sang step()) thì ghi rõ trong REVIEW_REQUEST.
Báo nghiệm thu: pytest tests/ -v, 4 script trên (dán nguyên văn), git log -3, git status; README; REVIEW_REQUEST.md.
Commit MỚI (không amend): "fix(clock): T0.2a theo Review 7" (không push). Dừng chờ review.
```


---
---

# Review 8: Nghiệm thu lại Task T0.2a (sau Review 7)

Ngày: 2026-11-01. Commit `c1a0270 fix(clock): T0.2a theo Review 7` là commit mới, không amend, chưa push. Working tree sạch trước khi reviewer thêm `review/t02c_*.py` và sửa 2 script đột biến cũ (xem mục 5). Phần Review 7 mà Antigravity commit vào REVIEW_LOG.md vẫn đúng nguyên văn bản reviewer viết.

## Kết luận: **CHƯA ĐẠT**

**Phần đã sửa đúng (reviewer chạy lại, số liệu khớp REVIEW_REQUEST):**
- 42/42 test xanh (22.55 s).
- 21/21 phép đo P1..P21 đạt.
- Bắt được 15/15 đột biến D và 14/14 đột biến E.

**Phần còn lỗi** (đo bằng 7 phép đo mới P22..P28 và 11 đột biến mới F1..F12, nhắm vào đường code mới của commit này):
1. **`gate_send_sync()` gọi mặc định (không hint) vẫn để một GRANT thả cả hai luồng** (P22). Đây đúng loại lỗi mức Cao của Review 6/7, chỉ còn sót ở cách gọi mặc định.
2. **`grant("A")` thả nhầm yêu cầu "AB"** (P23), vì server khớp hint theo tiền tố.
3. **Test chỉ bắt 2/11 đột biến F.** Các test mới lặp lại đúng kịch bản phép đo của reviewer, nhưng chọn dữ liệu sao cho code sai vẫn ra kết quả đúng. Ví dụ `test_p15` grant đúng yêu cầu cũ nhất, nên đột biến "GRANT thả waiter cũ nhất" (F1) vẫn qua.
4. `return True` nằm trong khối `finally` của `grant()` nuốt mọi ngoại lệ, và vì vậy che luôn đột biến F6.
5. PLAN §8.3 mục 4 yêu cầu NF tự thoát fallback "khi Collector kết nối và gửi lại TICK", nhưng client không có kết nối lại (P28). Collector khởi động lại từ 0 thì NF không bao giờ thoát fallback (P27).

---

## 1. Lệnh chạy lại (PowerShell, đứng ở `D:\InternViettel\Emu5G`)

```powershell
$env:PYTHONIOENCODING="utf-8"; $P="review\.venv\Scripts\python.exe"
& $P -m pytest tests/ -q -p no:cacheprovider                    # 42 passed
& $P review\t02a_probes.py 2>$null | Select-String '^\['        # P1..P14
& $P review\t02b_probes_new.py 2>$null | Select-String '^\['    # P15..P21
& $P review\t02c_probes.py 2>$null | Select-String '^\['        # P22..P28 (MỚI, Review 8)
& $P review\t02a_mutations.py                                   # D: 15/15
& $P review\t02b_mutations_new.py                               # E: 14/14
& $P review\t02c_mutations.py                                   # F: 2/11 (MỚI, Review 8)
```

## 2. Đã đo và xác nhận đúng

| Hạng mục Review 7 | Đo được | Đánh giá |
|---|---|---|
| T02-8 async không thả nhầm (P15) | A=True, B=False, server còn `['B.2']` | Đúng |
| T02-8 hint trùng (P16) | `[True, True]` | Đúng |
| T02-8 hint rỗng + X (P17) | `{'X': True, 'rong': False}` | Đúng (nhưng xem T02-15) |
| T02-9 grant gặp callback lỗi (P19) | không ngoại lệ, `is_paused=True`, now_ms 15 → 15 | Đúng |
| T02-11 now_ms() không bị chặn (P18) | 0.00 s | Đúng |
| T02-12 thoát fallback không lùi giờ (P20) | fallback=False, now_ms=677 | Đúng |
| T02-13 call_later trước TICK đầu (P21) | chạy sau 1.00 s | Đúng |
| T02-13 cancel trước TICK đầu (P26, mới) | chạy 0 lần | Đúng |
| T02-10 test giết E2..E14 | E 14/14, D 15/15 | Đúng |
| T02-14 TASKS ghi số test | "30 passed": file có đúng 30 test T0.2a | Đúng |
| T02-14 docstring simclock.py:4 | "SPEC.md §5 mục 4" | Đúng |
| Callback chờ GRANT 4.5 s ở chế độ từng bước (P24, mới) | không rơi vào fallback | Đúng (xem ghi chú mục 6) |
| grant() 20 lần với callback 50 ms (P25, mới) | now_ms tăng đúng 20 | Không tái hiện được race (xem T02-18) |
| P1..P14 | đạt, tỉ lệ nhịp 0.998 | Đúng |

## 3. Kết quả đo mới (dán nguyên văn)

```text
[P22] 2 gate_send_sync() không hint, grant() 1 lần -> kết quả [True, True], server còn chờ 1
[P23] SEND_REQ AB rồi A, chỉ grant('A') -> {'AB': True, 'A': False}, server còn chờ ['A.2']
[P24] callback chờ GRANT 4.5 s (collector vẫn gửi TICK) -> fallback lúc nào: không
[P25] pause, 20 lần grant(delta_ms=1), mỗi lần 1 callback 50 ms -> now_ms tăng 20 (đúng phải là 20)
[P26] call_later(50) rồi cancel, đều trước TICK đầu -> chạy 0 lần (đúng phải là 0)
[P27] TICK 5000, im 3.3 s (fallback=True), rồi TICK 0..290 -> fallback=True
[P28] tắt collector 3.5 s (fallback=True), bật collector mới cùng cổng 1.5 s -> NF có kết nối lại: False, fallback=True
```

```text
  [LỌT    ] F1 T02-8 GRANT thả waiter cũ nhất, không theo id     -> 30 passed in 22.52s
  [LỌT    ] F2 T02-8 async: id = hint (không thêm số đếm)        -> 30 passed in 22.50s
  [LỌT    ] F3 T02-8 sync: id = hint (không thêm số đếm)         -> 30 passed in 22.56s
  [LỌT    ] F4 T02-8 bộ đếm id không tăng                        -> 30 passed in 22.52s
  [LỌT    ] F5 T02-8 server grant: hint khớp theo tiền tố bất kỳ -> 30 passed in 22.61s
  [LỌT    ] F6 T02-9 SimClock không bọc callback                 -> 30 passed in 22.49s
  [BẮT ĐƯỢC] F7 T02-11 on_tick giữ _lock khi chạy callback        -> 1 failed, 28 passed in 23.46s
  [LỌT    ] F9 T02-12 thoát fallback: giờ = t_ms (đi lùi)        -> 30 passed in 22.47s
  [BẮT ĐƯỢC] F10 T02-12 bỏ so với mốc đầu fallback                -> 1 failed, 25 passed in 20.42s
  [LỌT    ] F11 T02-13 call_later trước TICK đầu không hoãn      -> 30 passed in 22.60s
  [LỌT    ] F12 T02-13 timer hoãn tính hạn từ 0 thay vì TICK đầu -> 30 passed in 22.45s
  Tổng: test bắt được 2/11 đột biến
```

(F8 bị reviewer bỏ: đột biến "không lấy lại `_lock`" chỉ làm hỏng kỷ luật khóa, không cho kết quả sai mà test kiểm được.)

## 4. Phải sửa (theo mức nghiêm trọng)

| # | Mức | Vấn đề | Nguồn | Tự kiểm |
|---|---|---|---|---|
| T02-15 | **Cao** | `gate_send_sync()` không hint: `req_id = ""`, nên vẫn chờ trên `_grant_event` dùng chung. Một `GRANT` trần thả mọi luồng đang chờ (simclock.py:762-779) | PLAN §8.3 mục 3 ("GRANT cho đúng yêu cầu đang chờ"); Review 7 T02-8 ("mỗi lần gate_send/gate_send_sync tự sinh id") | P22 → `[False, True]`, server còn chờ 1 |
| T02-16 | TB | `grant(seq_hint)` khớp thêm `hint.startswith(seq_hint[:50])` (simclock.py:475-479), nên grant("A") lấy nhầm "AB.1". Nguyên nhân gốc: `_next_req_id` cắt hint còn 50 ký tự (simclock.py:655), trong khi regex cho phép tới 64 | PLAN §8.3 mục 3 | P23 → `{'AB': False, 'A': True}`; thêm phép kiểm hint dài 64 ký tự vẫn grant được |
| T02-17 | TB | Test không bắt 9/11 đột biến F (F1–F6, F9, F11, F12) | Quy ước nghiệm thu từ Review 6: test phải phát hiện được hồi quy | `review/t02c_mutations.py` → 11/11 |
| T02-18 | Thấp | `grant()` vẫn tự gán `self.clock._paused` từ ngoài lớp SimClock và ngoài `clock._lock` (simclock.py:492-498), trái với chính REVIEW_REQUEST ("Tuyệt đối không can thiệp"). `return True` trong `finally` nuốt mọi ngoại lệ, kể cả `KeyboardInterrupt` (Python 3.14 báo SyntaxWarning, PEP 765), và che luôn F6. Ngoài ra `_in_resync_check` khiến `now_ms()` trả giá trị khác nhau tùy một cờ: khó đọc | Review 7 T02-9 | `grep -n "_paused" simclock.py` chỉ còn trong lớp SimClock; F6 bị bắt |
| T02-19 | TB (cần người dùng quyết) | Không có kết nối lại: `_recv_loop` thoát khi mất kết nối và không thử lại (P28). Ngay cả khi có, Collector khởi động lại sẽ đếm từ 0, và điều kiện `t_ms >= mốc fallback` từ chối (P27). Điều này trái PLAN §8.3 mục 4, câu cuối | PLAN §8.3 mục 4; SPEC §5 mục 4 | Phương án A: P28 `True, fallback=False`. Phương án B: TASKS/README ghi rõ giới hạn |
| T02-20 | Thấp | REVIEW_REQUEST mục 4 dán `git status` và `git log -3` **trước** khi commit (log thiếu `c1a0270`, status còn "modified"). Mục 1 ghi "advance_by bọc từng callback", thực tế là `call_at` bọc bằng `safe_cb` | Quy ước báo nghiệm thu: dán nguyên văn sau khi commit | Dán lại sau commit |

## 5. Thay đổi của reviewer trong `review/`

- **Mới:** `review/t02c_probes.py` (P22..P28) và `review/t02c_mutations.py` (F1..F12, bỏ F8).
- **Sửa:** `review/t02a_mutations.py` và `review/t02b_mutations_new.py`. Khi không tìm thấy chuỗi đột biến, script in `[KHÔNG ÁP ĐƯỢC]` rồi chạy tiếp thay vì dừng cả bộ. Lý do: sửa T02-15 và T02-18 đúng cách sẽ xóa các chuỗi mà D12, D14, D15 và E8 dò (`_grant_event.clear()`, `client_sock.sendall(b"GRANT\n")`, khối `_paused = was_paused`). Lúc đó các đột biến này được phép báo "không áp được", với điều kiện REVIEW_REQUEST liệt kê từng cái và chỉ ra test nào thay thế. Reviewer sẽ viết đột biến thay thế ở Review 9.

## 6. Hướng dẫn sửa (7 phần)

### T02-15 + T02-16: cổng phát định danh từng yêu cầu

**Vấn đề.**
- `gate_send_sync()` gọi không hint thì không sinh id, nên rơi lại vào `_grant_event` dùng chung: P22 cho `[True, True]`.
- Server khớp hint theo tiền tố, nên grant("A") lấy nhầm yêu cầu "AB": P23.

**File cần sửa.** `emu5g/common/simclock.py`: `SimClockClient.gate_send_sync`, `_next_req_id`, `_recv_loop` (nhánh GRANT), `SimClockServer.grant`. Thêm test vào `tests/test_t0_2a_simclock.py`.

**Cách code.**
1. `gate_send_sync` làm giống `gate_send`: `req_id = self._next_req_id(seq_hint or "req")`. Luôn gửi `SEND_REQ <req_id>` và luôn chờ trên Event riêng.
2. Xóa `_grant_event` cùng mọi chỗ dùng nó. Nhánh nhận `GRANT` trần (không id) chỉ ghi log WARNING rồi bỏ qua, không thả ai.
3. `_next_req_id`: không cắt hint nữa (`prefix = seq_hint or "req"`). Id dài tối đa 64 + 1 + số chữ số của bộ đếm, vẫn dưới giới hạn dòng 1024 byte.
4. `grant(seq_hint)` chỉ chọn yêu cầu đầu tiên có `hint == seq_hint` (khớp nguyên id) hoặc `hint.rsplit(".", 1)[0] == seq_hint` (khớp hint gốc). Bỏ hẳn nhánh `startswith`.
5. Server vẫn trả `GRANT <hint>` đúng nguyên id đã nhận.

**Bẫy bảo mật.**
- Id là dữ liệu đi qua socket. Server không được nối id vào lệnh hay log mà không cắt ngắn (log tối đa 80 ký tự như nhánh TICK hỏng).
- Regex `^[A-Za-z0-9_.-]{1,64}$` vẫn áp cho hint người gọi truyền vào.

**Bẫy dữ liệu và lỗi.**
- Hint chứa dấu chấm (vd. "a.b") cho id "a.b.7"; `rsplit(".", 1)[0]` trả "a.b". Đúng.
- grant(None) vẫn lấy yêu cầu cũ nhất.
- Khi đã xóa `_grant_event`, D15 không còn đối tượng để đột biến. Test "GRANT cũ không thả yêu cầu mới" phải còn, và chuyển sang kiểm theo id.

**Cách test.** Mỗi test phải chọn dữ liệu sao cho code sai cho ra kết quả khác:
- Hai `gate_send_sync()` không hint, `grant()` một lần: đúng một luồng True.
- Hai yêu cầu A (cũ) rồi B (mới), **grant B**: B True, A False. Test này giết F1; `test_p15` hiện chỉ grant A nên F1 vẫn qua.
- Hai yêu cầu cùng hint, kiểm hai id khác nhau trong `_pending_requests`: giết F2, F3, F4.
- "AB" tới trước "A", grant("A"): giết F5.
- Hint dài 64 ký tự vẫn grant được.

**Xong là khi.** P22 cho `[False, True]` (hoặc `[True, False]`) và server còn chờ 1. P23 cho `{'AB': False, 'A': True}`. F1–F5 bị bắt. P7, P15, P16, P17 vẫn đạt.

### T02-17: test phải giết F6, F9, F11, F12

**Vấn đề.** Test hiện tại đi đúng kịch bản phép đo nhưng không kiểm hệ quả, nên code sai vẫn qua.

**File cần sửa.** `tests/test_t0_2a_simclock.py`.

**Cách code.**
- **F6.** SimClock pause, đăng ký callback lỗi tại +1 và callback ghi lại tại +2, rồi `step(5)` hoặc `grant(delta_ms=5)`. Kiểm callback thứ hai **có chạy** và `now_ms` tăng đúng 5. Sau khi bỏ `return` trong `finally` (T02-18), F6 sẽ lộ.
- **F9.** Đưa LocalClock vào fallback để giờ fallback vượt xa TICK kế tiếp (vd. TICK 100, chờ quá ngưỡng thêm 0.5 s, rồi TICK 110). Kiểm `now_ms() >= giờ fallback lúc trước` chứ không phải `>= 110`: `test_e13` hiện chỉ kiểm `>= 110`, nên F9 vẫn qua.
- **F11 và F12.** `call_later(1000)` trước TICK đầu, rồi gửi TICK 5000 và 5990: chưa được chạy. Gửi TICK 6000: chạy đúng 1 lần, callback thấy `now_ms() == 6000`.

**Bẫy bảo mật.** Không có.

**Bẫy dữ liệu và lỗi.**
- Dùng `timeout_s` nhỏ (0.1 s) như `test_e12` để test chạy nhanh.
- Gọi `on_tick()` trực tiếp thay vì qua socket để kết quả không phụ thuộc thời gian thật.

**Cách test.** `review/t02c_mutations.py`.

**Xong là khi.** F 11/11, D và E không lọt cái nào (cái "không áp được" phải liệt kê kèm test thay thế), pytest dưới 40 s.

### T02-18: `grant()` dùng `SimClock.step()`

**Vấn đề.**
- `grant()` tự gán `clock._paused` ngoài khóa của SimClock.
- `return` nằm trong `finally`, nên mọi ngoại lệ bị nuốt.

**File cần sửa.** `emu5g/common/simclock.py`: `SimClockServer.grant`, `LocalClock.now_ms`, `LocalClock.on_tick`.

**Cách code.**
1. Thay khối `was_paused / _paused = False / try / finally` bằng `if delta_ms > 0: self.clock.step(delta_ms)`, sau đó `return True` nằm ngoài mọi `finally`. `step()` giữ `clock._lock` suốt quá trình nên ticker không chen vào được.
2. Bỏ cờ `_in_resync_check`. Trong `on_tick`, đọc thẳng `fb_base = self._fallback_base_sim_ms` và `now_fb = self.now_ms()`, so `t_ms >= fb_base`.

**Bẫy bảo mật.** Không có.

**Bẫy dữ liệu và lỗi.** `step()` gọi `advance_by()` trong RLock. Callback chạy trong RLock, nên callback gọi `call_later` vẫn được (RLock cho phép vào lại).

**Cách test.** F6 (xem T02-17). P5 và P19 vẫn đạt.

**Xong là khi.**
- `grep -n "_paused" emu5g/common/simclock.py` chỉ ra các dòng trong lớp `SimClock`.
- `grep -n "_in_resync_check"` không ra gì.
- Không còn `return` nằm trong `finally`.

### T02-19: kết nối lại collector (cần người dùng quyết)

**Vấn đề.** PLAN §8.3 mục 4 có ghi "Khi Collector kết nối và gửi lại TICK ... tự động thoát fallback". Nhưng client không kết nối lại (P28), và Collector mới đếm từ 0 thì bị từ chối (P27).

**Hai phương án:**
- **A. Làm ngay.**
  - `_recv_loop` mất kết nối thì một luồng thử kết nối lại mỗi 0.5 s.
  - Khi kết nối lại thành công, coi đó là "kỷ nguyên mới": lưu `offset = now_ms_fallback - t_ms_đầu`, từ đó `now_ms = t_ms + offset`. Giờ cục bộ không lùi, và timer cũ vẫn giữ đúng hạn tương đối.
- **B. Ghi giới hạn.** Ghi rõ vào TASKS T0.2a và README: "chưa hỗ trợ collector khởi động lại; NF giữ fallback tới khi tắt". Đề xuất sửa câu cuối PLAN §8.3 mục 4 để người dùng duyệt. Phần cài kết nối lại để tới task tích hợp Collector.

**File cần sửa.** A: `SimClockClient`, `LocalClock.on_tick`. B: `TASKS.md`, `README.md` và một đề xuất trong REVIEW_REQUEST.

**Bẫy bảo mật.** A: giới hạn số lần thử, hoặc dùng backoff, để không spam kết nối.

**Bẫy dữ liệu và lỗi.** A: hai kết nối song song cùng đẩy TICK vào `_tick_queue`. Phải đóng hẳn socket cũ trước khi mở socket mới.

**Cách test.** A: P27 và P28 cho `fallback=False`, `now_ms` không lùi. B: đọc TASKS và README.

**Xong là khi.** Người dùng đã chọn A hoặc B, và tiêu chí của phương án đó đạt.

### T02-20: hồ sơ nghiệm thu

**Vấn đề.** `git status` và `git log -3` được dán trước khi commit, và một mô tả không khớp code.

**File cần sửa.** `REVIEW_REQUEST.md`.

**Cách code.**
- Commit trước, rồi mới chạy và dán `git log -3` và `git status`.
- Mỗi câu "đã làm X" phải chỉ ra được dòng code tương ứng.

**Bẫy bảo mật.** Không có.

**Bẫy dữ liệu và lỗi.** Không amend để chèn REVIEW_REQUEST. Nếu cần, tạo commit thứ hai "docs: REVIEW_REQUEST T0.2a".

**Cách test.** So `git log -3` trong REVIEW_REQUEST với `git log -3` thật.

**Xong là khi.** Hai bản trùng nhau.

**Ghi chú (không bắt sửa).** Mốc sống `_last_tick_mono` chỉ được cập nhật trong luồng dispatch. Nếu callback chặn quá 3 s thì về lý thuyết watchdog có thể báo fallback giả ngay sau khi callback trả về. P24 không tái hiện được, vì luồng dispatch giành khóa trước. Nên chuyển việc cập nhật mốc sống sang `_recv_loop` (luồng nhận) khi có dịp.

## 7. Prompt dán sang Antigravity

```text
Đọc Emu5G/REVIEW_LOG.md, mục "Review 8". Kết luận: T0.2a CHƯA ĐẠT. P1..P21 đạt, D 15/15, E 14/14, 42 passed;
nhưng còn 2 lỗi ở cổng phát (P22, P23) và test chỉ bắt 2/11 đột biến mới (review/t02c_mutations.py).
Không push, không sửa file trong review/.

Sửa trong emu5g/common/simclock.py + tests/test_t0_2a_simclock.py (chi tiết ở Review 8 mục 6):
T02-15 (Cao) gate_send_sync() không hint vẫn chờ _grant_event chung -> 1 GRANT thả 2 luồng (P22).
       Luôn req_id = _next_req_id(seq_hint or "req") như gate_send; xóa _grant_event; GRANT không id chỉ log WARNING.
T02-16 grant(seq_hint) chỉ khớp hint == seq_hint hoặc hint.rsplit(".",1)[0] == seq_hint; bỏ nhánh startswith
       (grant("A") đang thả nhầm "AB", P23). _next_req_id không cắt hint còn 50 ký tự.
T02-17 Thêm test giết F1..F6, F9, F11, F12. Mỗi test chọn dữ liệu để code sai cho kết quả khác:
       grant yêu cầu MỚI hơn (không phải cũ nhất); kiểm 2 id khác nhau khi hint trùng; "AB" trước "A";
       callback lỗi rồi callback sau vẫn chạy + now_ms tăng đúng delta; thoát fallback now_ms >= giờ fallback
       (không chỉ >= t_ms); call_later(1000) trước TICK đầu, TICK 5000 -> chạy đúng tại 6000.
T02-18 grant(): dùng self.clock.step(delta_ms), không gán clock._paused ngoài lớp SimClock, không return trong finally;
       bỏ cờ _in_resync_check (so t_ms với _fallback_base_sim_ms trực tiếp).
T02-19 Kết nối lại collector (PLAN §8.3 mục 4, P27/P28): CHỜ người dùng chọn A (làm ngay) hoặc B (ghi giới hạn vào
       TASKS/README). Nếu người dùng chưa chọn: làm B.
T02-20 REVIEW_REQUEST: commit trước rồi mới dán git log -3 / git status thật; sửa câu "advance_by bọc từng callback".

Xong là khi:
  review/.venv/Scripts/python.exe review/t02c_probes.py      -> P22 một True một False, server còn chờ 1;
      P23 {'AB': False, 'A': True}; P24..P26 như cũ; P27/P28 theo phương án đã chọn
  review/.venv/Scripts/python.exe review/t02c_mutations.py   -> 11/11
  review/t02a_mutations.py và review/t02b_mutations_new.py   -> không LỌT; cái nào "KHÔNG ÁP ĐƯỢC" (dự kiến D12, D14,
      D15, E8) thì liệt kê trong REVIEW_REQUEST kèm tên test thay thế
  review/t02a_probes.py, review/t02b_probes_new.py           -> P1..P21 vẫn đạt; pytest < 40 s
Báo nghiệm thu: pytest tests/ -v, 6 script trên (dán nguyên văn), git log -3, git status (chạy SAU khi commit);
README; REVIEW_REQUEST.md. Commit MỚI (không amend): "fix(clock): T0.2a theo Review 8" (không push). Dừng chờ review.
```


---
---

# Review 9: Nghiệm thu lại Task T0.2a (sau Review 8)

Ngày: 2026-11-01. Có hai commit mới, không amend, chưa push:
- `0211977 fix(clock): T0.2a theo Review 8` (code, test, TASKS, README, và script của reviewer);
- `054dd3e docs: ho so nghiem thu T0.2a Review 8` (REVIEW_REQUEST, REVIEW_LOG).

Phần Review 8 mà Antigravity commit vẫn đúng nguyên văn bản reviewer viết. Lần này `git log -3` và `git status` trong REVIEW_REQUEST được dán sau khi commit, khớp với thực tế.

## Kết luận: **ĐẠT** (kèm 2 việc nhỏ chuyển sang task sau)

Tất cả tiêu chí "Xong là khi" của Review 8 đều đạt khi reviewer chạy lại. Reviewer viết thêm bộ đột biến G để thay cho các đột biến cũ không còn áp được: test bắt được 7/9. Hai đột biến lọt (G6, G8) chỉ ra test còn thiếu, không phải code sai: code hiện tại xử lý đúng cả hai trường hợp.

## 1. Lệnh chạy lại (PowerShell, đứng ở `D:\InternViettel\Emu5G`)

```powershell
$env:PYTHONIOENCODING="utf-8"; $P="review\.venv\Scripts\python.exe"
& $P -m pytest tests/ -q -p no:cacheprovider                    # 50 passed
& $P review\t02a_probes.py 2>$null | Select-String '^\['        # P1..P14
& $P review\t02b_probes_new.py 2>$null | Select-String '^\['    # P15..P21
& $P review\t02c_probes.py 2>$null | Select-String '^\['        # P22..P28
& $P review\t02a_mutations.py                                   # D 12/15, 3 không áp được
& $P review\t02b_mutations_new.py                               # E 12/14, 2 không áp được
& $P review\t02c_mutations.py                                   # F 10/11, 1 không áp được
& $P review\t02d_mutations.py                                   # G 7/9 (MỚI, Review 9)
```

## 2. Đã đo và xác nhận đúng

| Hạng mục | Đo được | Đánh giá |
|---|---|---|
| pytest | 50 passed in 24.84 s (12 T0.1 + 38 T0.2a) | Đúng, dưới 40 s |
| T02-15 sync không hint (P22) | `[False, True]`, server còn chờ 1 | Đúng |
| T02-16 khớp hint (P23) | `{'A': True, 'AB': False}`, còn chờ `['AB.3']` | Đúng |
| P17 sau khi bỏ `_grant_event` | `{'X': True, 'rong': False}`, còn chờ `'req.5'` | Đúng: yêu cầu không hint giờ cũng có id riêng |
| T02-18 | `_paused` chỉ còn trong lớp SimClock; `_in_resync_check` không còn; `return` không còn nằm trong `finally` | Đúng (grep) |
| T02-17 đột biến F | 10/11; F10 không áp được vì cờ đã bị xóa, G5 thay thế và bị bắt | Đúng |
| D, E | 0 LỌT; D12, D14, D15, E8, E13 không áp được | Đúng; G1–G4 thay thế và đều bị bắt |
| T02-19 | TASKS T0.2a và README ghi giới hạn "chưa hỗ trợ collector khởi động lại" (phương án B); P27 và P28 vẫn `fallback=True` như đã ghi | Đúng với phương án B |
| T02-20 | git log và status dán sau khi commit; câu "safe_cb ở call_at" đã sửa | Đúng |
| P1..P21, P24..P26 | đều đạt; nhịp TICK tỉ lệ 1.000 | Đúng |

Kết quả bộ G (dán nguyên văn):

```text
  [BẮT ĐƯỢC] G1 (thay D12) grant() không gửi GRANT            -> 1 failed, 5 passed in 19.80s
  [BẮT ĐƯỢC] G2 (thay D14) grant() không tiến giờ             -> 1 failed, 11 passed in 17.90s
  [BẮT ĐƯỢC] G3 (thay E8) step() không khôi phục pause        -> 1 failed, 13 passed in 18.11s
  [BẮT ĐƯỢC] G4 (thay E13) không bao giờ thoát fallback       -> 1 failed, 25 passed in 20.40s
  [BẮT ĐƯỢC] G5 (thay F10) so TICK với giờ fallback hiện tại  -> 1 failed, 25 passed in 20.40s
  [LỌT    ] G6 T02-15 GRANT trần thả mọi waiter sync         -> 38 passed in 24.74s
  [BẮT ĐƯỢC] G7 T02-15 sync không hint gửi SEND_REQ không id  -> 1 failed, 12 passed in 19.99s
  [LỌT    ] G8 T02-16 grant() bỏ khớp nguyên id              -> 38 passed in 24.77s
  [BẮT ĐƯỢC] G9 T02-16 grant() bỏ khớp hint gốc               -> 1 failed, 5 passed in 17.80s
  Tổng: test bắt được 7/9 đột biến
```

## 3. Việc còn lại (không chặn nghiệm thu)

| # | Mức | Việc | Nguồn | Tự kiểm |
|---|---|---|---|---|
| T02-21 | Thấp | Chưa có test cho trường hợp server gửi `GRANT` trần (không id): client phải bỏ qua, không thả luồng nào. Server hiện tại không bao giờ gửi kiểu này, nên đây chỉ là chỗ hở trong test | PLAN §8.3 mục 3; Review 8 T02-15 | G6 bị bắt |
| T02-22 | Thấp | Chưa có test cho `grant("<id đầy đủ>")`, ví dụ `grant("A.7")`. Test hiện tại chỉ grant theo hint gốc. Giao diện từng bước ở T0.3b sẽ cần grant theo id, vì danh sách chờ hiện ra dưới dạng id | PLAN §8.3 mục 3 | G8 bị bắt |
| — | Ghi chú | Mốc sống `_last_tick_mono` chỉ được cập nhật trong luồng dispatch (đã nêu ở Review 8). P24 không tái hiện được lỗi. Nên chuyển việc cập nhật này sang `_recv_loop` khi làm T0.3a | — | — |

**Hai quyết định đang chờ người dùng** (Antigravity tự ghi "theo quyết định của người dùng", nhưng trong phiên review người dùng chưa xác nhận):
1. PLAN §8.3 mục 3: Antigravity đã sửa thành "GRANT mặc định +1 ms, `advance_to_next_timer()` là lệnh riêng".
2. PLAN §8.3 mục 4: chọn phương án B, cùng câu đề xuất ở REVIEW_REQUEST mục 2.4 (kết nối lại để tới T0.3a).

Khi người dùng duyệt, Antigravity sửa PLAN theo đúng câu đã duyệt.

Việc còn treo từ Review 3: R3-1 (heuristic MAC) và R3-2 (kiểm CRC32c SCTP) phải làm xong trước khi nghiệm thu T0.3a.

## 4. Prompt dán sang Antigravity

```text
Đọc Emu5G/REVIEW_LOG.md, mục "Review 9". Kết luận: T0.2a ĐẠT (50 passed; P1..P28 đạt; D/E/F không LỌT;
bộ mới review/t02d_mutations.py bắt 7/9). Không push, không sửa file trong review/.

Bước 1, commit riêng "test(clock): T0.2a bổ sung theo Review 9" (không amend):
T02-21 Thêm test: server giả gửi "GRANT\n" (không id) khi có 2 gate_send_sync đang chờ -> cả 2 trả False sau timeout
       (giết G6).
T02-22 Thêm test: 2 yêu cầu cùng hint "A" (id A.n, A.m), grant đúng id của yêu cầu SAU -> yêu cầu sau True,
       yêu cầu trước False (giết G8).
Xong là khi: review/.venv/Scripts/python.exe review/t02d_mutations.py -> 9/9; pytest tests/ vẫn xanh, < 40 s.

Bước 2: chưa sửa PLAN §8.3 mục 3 và mục 4 cho tới khi người dùng duyệt (xem Review 9 mục 3).

Bước 3: bắt đầu T0.2b (Air Process) theo TASKS.md, dùng LocalClock/gate_send của T0.2a cho mọi timer;
không dùng asyncio.sleep/time.time cho timer giao thức (PLAN §8.4). Commit MỚI riêng cho T0.2b.
Báo nghiệm thu T0.2b: pytest tests/ -v, các lệnh test trong TASKS T0.2b (dán nguyên văn), toàn bộ script t02*
của review/ (vẫn phải đạt), git log -3, git status (chạy SAU khi commit), README, REVIEW_REQUEST.md. Dừng chờ review.
```

### Bổ sung Review 9: người dùng đã duyệt (2026-11-01)

Người dùng trả lời trong phiên review: **"Duyệt cả hai"**.
1. PLAN §8.3 mục 3, theo bản hiện có từ commit `51ba646`: GRANT mặc định +1 ms; `advance_to_next_timer()` là lệnh riêng. Giữ nguyên.
2. PLAN §8.3 mục 4, phương án B: Antigravity thay câu cuối của mục 4 bằng đúng câu đề xuất ở REVIEW_REQUEST (Review 8) mục 2.4: chưa hỗ trợ Collector khởi động lại giữa chừng; NF giữ fallback tới khi tiến trình kết thúc; kết nối lại và đồng bộ kỷ nguyên mới để tới T0.3a. Khi sửa, đổi luôn "SPEC §5.4" trong mục 4 thành "SPEC §5 mục 4".

Bước 2 của prompt Review 9 vì vậy đổi thành: sửa PLAN §8.3 mục 4 như trên, gộp vào commit "test(clock): ..." hoặc tách thành commit "docs(plan): §8.3 mục 4 phương án B".


---
---

# Review 10: Nghiệm thu Task T0.2b (Air Process và tranh chấp PRACH)

Ngày: 2026-11-01. Có bốn commit mới, không amend, chưa push:
- `1ab28bc test(clock): T0.2a bổ sung theo Review 9`: thêm test G6, G8. Antigravity cũng commit luôn REVIEW_LOG Review 9 và `review/t02d_mutations.py`. Reviewer đã so: nội dung khớp nguyên văn.
- `bd006db docs(plan): §8.3 mục 4 phương án B`: PLAN và TASKS T0.3a.
- `7ffaded feat(radio): T0.2b Air Process and PRACH contention`: `emu5g/radio/air.py`, `channel.py`, `radio_config.yaml`, 3 test.
- `8766f74 docs: ho so nghiem thu T0.2b Review 10`.

## Kết luận

- **Phần T0.2a bổ sung và PLAN §8.3: ĐẠT.** Bộ G bắt 9/9. PLAN §8.3 mục 4 dùng đúng câu đã duyệt, và đã đổi "SPEC §5.4" thành "SPEC §5 mục 4". TASKS T0.3a có thêm dòng nghiệm thu P27/P28.
- **T0.2b: CHƯA ĐẠT.** 3 test của TASKS đều xanh. Tuy vậy, phép đo của reviewer cho thấy:
  - UE không tranh chấp vẫn bị coi là thua (P34).
  - Backoff không ngẫu nhiên. UE phát lại luôn bằng preamble 23, slot 1 (P29, P30, P32).
  - Một UE treo làm cả Air đứng (P38).
  - Bộ test chỉ bắt 4/12 đột biến mới (`review/t02e_mutations.py`).

## 1. Lệnh chạy lại (PowerShell, đứng ở `D:\InternViettel\Emu5G`)

```powershell
$env:PYTHONIOENCODING="utf-8"; $P="review\.venv\Scripts\python.exe"
& $P -m pytest tests/ -q -p no:cacheprovider                    # 55 passed
& $P -m pytest tests/test_t0_2b_air_rach.py -v -p no:cacheprovider   # 3 passed
& $P review\t02a_probes.py 2>$null | Select-String '^\['        # P1..P14
& $P review\t02b_probes_new.py 2>$null | Select-String '^\['    # P15..P21
& $P review\t02c_probes.py 2>$null | Select-String '^\['        # P22..P28
& $P review\t02e_probes.py 2>$null | Select-String '^\['        # P29..P41 (MỚI, T0.2b)
& $P review\t02a_mutations.py; & $P review\t02b_mutations_new.py
& $P review\t02c_mutations.py; & $P review\t02d_mutations.py
& $P review\t02e_mutations.py                                   # H 4/12 (MỚI, T0.2b)
```

## 2. Đã đo và xác nhận đúng

| Hạng mục | Đo được | Đánh giá |
|---|---|---|
| pytest toàn bộ | 55 passed in 26.44 s | Đúng |
| Lệnh test TASKS T0.2b | 3 passed in 0.91 s (TASKS kỳ vọng 3 passed) | Đúng |
| T02-21, T02-22 | G 9/9 bắt được; G6: `1 failed, 38 passed`; G8: `1 failed, 39 passed` | Đúng |
| Hồi quy T0.2a | P1..P28 như Review 9: P22 `[False, True]`, P23 `{'A': True, 'AB': False}`, P27/P28 `fallback=True` (đúng với phương án B) | Đúng |
| Bộ D, E, F, G (chạy lại) | D 12/15, E 12/14, F 10/11, G 9/9; 0 LỌT (các mục còn lại không áp được, đã có G thay) | Đúng |
| PLAN §8.3 mục 4 | đúng câu đã duyệt; "SPEC §5 mục 4" | Đúng |
| TR 38.901 Bảng 7.4.1-1, tự tính lại | d'BP = 4·24·0.5·2.55e9/3e8 = 408 m; d3D(50 m) = 55.25 m; PL'NLOS = 13.54 + 39.08·log10(55.25) + 20·log10(2.55) = 89.76 dB; P_RE = 46 − 10·log10(3276) = 10.847 dBm; RSRP(50 m) = −78.91 dBm; RSRP(1000 m) = −128.07 dBm | Khớp code và PLAN §4 |
| Lọc theo ngưỡng vật lý | UE ở 50 m nhận SIB1, `rsrp_dbm` = −78.91; UE ở 6000 m không nhận gì; không dùng Q_rxlevmin | Đúng PLAN §1.3 mục 1 |
| Khung TCP | tiền tố 4 byte Big-endian, đọc đủ n byte (`recv_exact`) | Đúng PLAN §1.5 |
| Backoff chạy trên giờ ảo (P32) | backoff 40 ms: tại t = 39 phát lại 0 Msg1, tại t = 40 phát lại 1 Msg1 | Đúng PLAN §8.4 (không dùng `time.sleep`) |
| Bind | Air mặc định `127.0.0.1:38400` | Đúng PLAN §1.2, §1.5 |

## 3. Phải sửa (xếp theo mức nghiêm trọng)

| # | Mức | Vấn đề (đo được) | Nguồn | Tự kiểm |
|---|---|---|---|---|
| T02b-1 | **Cao** | **Msg4 không lọc theo TC-RNTI.** Air gửi Msg4 tới mọi UE cùng PCI (`_handle_msg4`). UE cũng không so `tc_rnti`. P34: hai UE dùng preamble khác nhau (TC-RNTI 110 và 120); gNB gửi Msg4 đúng cho từng UE. Kết quả: `state=['CONNECTED', 'BACKOFF']`. UE2 nhận Msg4 của UE1 và tưởng mình thua. Story 1 (SPEC kịch bản S1.1, S1.2) sẽ sai mỗi khi hai UE RACH gần nhau | TS 38.321 §5.1.5 (PDCCH gửi tới TEMPORARY_C-RNTI); PLAN §1.3 mục 2 ("gNB chỉ gửi Msg4 cho 1 UE") | P34 → cả hai `CONNECTED`, `had_contention_failure=[False, False]` |
| T02b-2 | **Cao** | **Backoff không ngẫu nhiên, đặt sai bản tin, phát lại cố định.** P29: 20 lần thua với backoff 60 ms đều lùi đúng `[60]`. P30: khi thiếu trường, UE lấy hằng số 20 ms. Backoff nằm trong Msg4 (`backoff_ms`); chuẩn đặt BI trong Msg2. P32: lần đầu dùng preamble 5, slot 7, lần phát lại luôn là preamble 23, slot 1. Hậu quả: hai UE cùng thua sẽ cùng lúc phát lại cùng preamble, cùng slot, nên đụng nhau mãi | TASKS T0.2b ("lùi thời gian ngẫu nhiên"); PLAN §1.3 mục 2; TS 38.321 §5.1.4 (BI trong RAR, Bảng 7.2-1), §5.1.5 (chọn đều trong [0, PREAMBLE_BACKOFF]), §5.1.2 (chọn preamble ngẫu nhiên đều); PLAN §4 (seed 20261031) | P29 → nhiều giá trị khác nhau, đều trong [0, 60]; chạy 2 lần cùng seed thì ra cùng dãy; P32 → slot phát lại lấy từ giờ ảo, preamble chọn ngẫu nhiên |
| T02b-3 | **Cao** | **Một UE treo làm cả Air đứng.** `_handle_broadcast`, `_handle_msg4` và các hàm khác gọi `sendall` khi đang giữ `self._lock`. P38: một UE không đọc socket, gNB phát 200 khung 1 MB. Sau đó Msg1 của UE khác không tới gNB trong 3 s, `Air._lock` vẫn bị giữ. Đối chứng không phát khung lớn: Msg1 tới ngay. Ở chế độ từng bước, luồng nhận của UE có thể đứng chờ GRANT (PLAN §8.3 mục 3), nên tình huống này có thật | PLAN §1.5 (không làm tắc luồng báo hiệu); PLAN §8.3 mục 3 | P38 → gNB nhận Msg1 `True`, lock không bị giữ |
| T02b-4 | Trung bình | **Bản tin hỏng làm chết luồng của kết nối.** P36: REGISTER thiếu `entity_id` gây `KeyError`; khung JSON là mảng `[1,2]` gây `AttributeError`. Luồng `_client_handler` chết nhưng socket vẫn mở và kết nối thành điếc: REGISTER đúng gửi sau đó không được nhận | PLAN §1.5 (xử lý lỗi runtime); bài học T02-2 ở Review 6 | P36 → REGISTER đúng sau bản tin hỏng vẫn đăng ký được; danh sách luồng chết rỗng |
| T02b-5 | Trung bình | **UE kết nối lại thì bị xóa.** P37: ue1 kết nối lại (cùng `entity_id`). Khi kết nối cũ đóng, phần dọn dẹp xóa luôn bản ghi mới: `'ue1' còn trong Air: False`, kết nối mới nhận 0 MIB | — (lỗi logic dọn dẹp, `air.py` dòng 191–194) | P37 → `True`, nhận 1 MIB |
| T02b-6 | Trung bình | **"Slot" không gắn với giờ ảo, bảng tranh chấp không bao giờ xóa.** `AirProcess.clock` là `None` (Air không dùng SimClock), slot do UE tự khai. P35: ue1, ue2 RACH ở slot 0, preamble 23; về sau ue3 RACH một mình cùng slot/preamble đó. Kết quả: RAR mới gửi tới cả ue1, ue2, ue3, và `_prach_records[(1,0,23)]=['ue1','ue2','ue3']` cứ phình ra | TASKS T0.2b ("Phụ thuộc: T0.2a, dùng SimClock"); PLAN §1.3 mục 2 ("cùng một khe thời gian") | P35 → RAR thứ hai chỉ tới ue3; bảng không còn khóa cũ sau khi hết cửa sổ RAR |
| T02b-7 | Trung bình | **UE có thể kẹt vĩnh viễn.** P31: `backoff_ms` = `"abc"`, `-5` hoặc `None` (đến từ mạng) gây `TypeError`/`ValueError` trong callback. UE ở `BACKOFF` mãi, sau 10 s ảo không phát lại. P33: gửi Msg3 rồi không có Msg4, sau 5000 ms ảo UE vẫn ở `WAIT_MSG4`, vì không có ra-ContentionResolutionTimer | TS 38.321 §5.1.5; TS 38.331 `RACH-ConfigCommon` (`ra-ContentionResolutionTimer` sf8..sf64) | P31 → bỏ giá trị xấu, dùng BI mặc định, vẫn phát lại; P33 → hết timer thì coi là thua và vào backoff |
| T02b-8 | Trung bình | **`radio_config.yaml` không phải nguồn duy nhất.** P39: eNB1 (1.835 GHz, 100 PRB) ở 500 m, Air báo −116.32 dBm, là giá trị của n41. Theo cấu hình phải là −109.10 dBm (lệch 7.2 dB). P40: `AirClient('gnb2')` không truyền vị trí; Air ghi (0, 0) thay vì (1200, 0) vì AirClient luôn gửi vị trí mặc định. `p_tx_dbm` từng cell cũng bị bỏ qua. `d_bp_prime_m`, `p_tx_re_dbm` trong YAML là giá trị dẫn xuất, không ai đọc, dễ lệch khi đổi cấu hình | PLAN §4; `radio_config.yaml` dòng 1 ("Single Source of Truth") | P39 → −109.10 dBm; P40 → (1200.0, 0.0) |
| T02b-9 | Thấp | **Air tin trường tự khai.** P41: một UE gửi BROADCAST với `source_id='gnb1'`, và UE khác nhận được. `ue_id` trong PRACH cũng lấy từ bản tin chứ không từ kết nối (P35 cho một socket khai là `ue2`). Ngoài ra, `ue_identity` mặc định là `ue_rand_<id>`, không phải randomValue 39 bit | PLAN §1.3; TS 38.331 `InitialUE-Identity` | P41 → 0 bản; Air dùng định danh của kết nối |
| T02b-10 | **Cao (test)** | **Test chỉ bắt 4/12 đột biến** (`review/t02e_mutations.py`). Các đột biến LỌT: H1, H2 (phát lại ngay, không chờ backoff: test 3 chờ 0.2 s thật nên không phân biệt được), H3 (ngưỡng `>=` thành `>`), H4 (bỏ kẹp 10 m), H5, H6 (sai công thức LOS: test chỉ đo 2 điểm, NLOS đều thắng), H7 (gửi RAR cho mọi UE), H12 (bỏ giới hạn khung) | TASKS T0.2b ("gửi lại Msg1 sau thời gian quy định"); bài học Review 7 | `review/t02e_mutations.py` → 12/12 |

**Ghi chú phạm vi (không chặn).** `channel.py` thuộc T0.5 theo TASKS. Ở T0.2b chấp nhận phần pathloss/RSRP. T0.5 vẫn phải tự có test riêng cho shadowing, seed, SINR, RSRQ (TASKS T0.5).

Việc treo từ trước: R3-1 (heuristic MAC) và R3-2 (kiểm CRC32c SCTP) phải xong trước khi nghiệm thu T0.3a.

## 4. Hướng dẫn sửa (7 phần)

### Vấn đề
Air và UE đã chạy được kịch bản trong test, nhưng chưa đúng thủ tục RACH:
- Msg4 không theo TC-RNTI.
- Backoff không theo chuẩn.
- Slot không gắn với giờ ảo.
- Air dễ đứng hoặc chết luồng khi gặp kết nối xấu.
- Bộ test không phân biệt được code đúng với code sai ở 8/12 chỗ.

### File cần sửa
- `emu5g/radio/air.py`: `AirProcess`, `UeRachController`.
- `radio_config.yaml`, phần mới `rach` (BI, `ra_contention_resolution_timer_ms`, `seed`).
- `tests/test_t0_2b_air_rach.py`: thêm test, giữ 3 test cũ. Khi tăng số test, sửa luôn dòng "kỳ vọng" trong TASKS T0.2b.
- Không sửa `review/`.

### Cách code
1. **Msg4 theo TC-RNTI (T02b-1).**
   - Khi Air chuyển RAR, lưu `tc_rnti → [ue_id đã nhận RAR này]`.
   - `_handle_msg4` chỉ gửi cho các UE trong danh sách đó, rồi xóa khóa.
   - Phía UE, ở `WAIT_MSG4`, bỏ qua Msg4 có `tc_rnti != self.tc_rnti`.
2. **Backoff (T02b-2, T02b-7).**
   - Đưa trường `bi` (chỉ số 0..13 theo TS 38.321 Bảng 7.2-1) vào Msg2. UE lưu `PREAMBLE_BACKOFF`; nếu RAR không có BI thì dùng 0.
   - Khi thua (Msg4 sai identity, hoặc hết `ra-ContentionResolutionTimer`), UE chọn `random.Random(seed).randint(0, PREAMBLE_BACKOFF)`. Seed lấy từ cấu hình, kèm `ue_id` để hai UE không ra cùng dãy.
   - Kiểm kiểu: BI không phải số nguyên trong [0, 13] thì ghi cảnh báo và dùng 0.
   - Bật `ra-ContentionResolutionTimer` bằng `local_clock.call_later` ngay khi gửi Msg3, và hủy khi nhận Msg4 hợp lệ.
   - Phát lại: chọn preamble ngẫu nhiên (cùng bộ sinh số); slot tính từ giờ ảo.
3. **Slot theo giờ ảo (T02b-6).**
   - Air nhận `clock` (SimClock hoặc LocalClock). Slot = `now_ms // slot_ms`, với `slot_ms` = 0.5 ms cho SCS 30 kHz (TS 38.211 §4.3.2). Nếu muốn dùng số nguyên ms thì ghi rõ quy ước trong PLAN.
   - Không tin trường `slot` từ UE.
   - Xóa `_prach_records[key]` khi đã gửi RAR, hoặc khi hết cửa sổ RAR.
4. **Không gửi socket khi giữ khóa (T02b-3).**
   - Trong khóa chỉ chụp danh sách `(sock, msg)`, rồi nhả khóa mới `sendall`.
   - Tốt hơn: mỗi kết nối có một hàng đợi gửi có giới hạn và một luồng gửi riêng. Hàng đợi đầy thì bỏ bản tin, đếm số bản bị bỏ (giống quy tắc hàng đợi trace ở PLAN §1.5).
5. **Chống bản tin hỏng (T02b-4, T02b-9).**
   - Bọc `_handle_message` trong `try/except Exception`: ghi log, bỏ bản tin, giữ kết nối.
   - Bản tin không phải `dict` thì bỏ.
   - Khi REGISTER, kiểm `entity_id` là chuỗi ngắn, `entity_type` thuộc {gnb, enb, ue}. Dùng giới hạn khung riêng cho Air (ví dụ 1 MiB) thay vì 10 MiB.
   - BROADCAST, RAR, Msg4 chỉ nhận từ kết nối đã đăng ký là gnb/enb. `source_id` và `ue_id` lấy từ `_sock_to_entity[sock]`.
6. **Kết nối lại (T02b-5).** Khi dọn dẹp, chỉ xóa `_entities[eid]` nếu `_entities[eid]["sock"] is sock`. Xóa luôn `_pci_to_gnb` khi gNB rời đi.
7. **Cấu hình (T02b-8).**
   - Khi tính RSRP, lấy `fc_ghz`, `prb`, `p_tx_dbm` của đúng cell nguồn (khớp theo `entity_id`, hoặc theo PCI).
   - `AirClient.position` mặc định là `None` và không gửi trường này, để Air lấy vị trí từ `radio_config.yaml`.
   - Xóa `d_bp_prime_m`, `p_tx_re_dbm` khỏi YAML, hoặc chuyển chúng vào chú thích.

### Bẫy bảo mật
- Không `eval`, không `pickle`.
- Không bind `0.0.0.0` (PLAN §1.5). Kiểm `host` bắt đầu bằng `127.0.0.` khi khởi tạo Air.
- Giới hạn độ dài khung **trước** khi cấp bộ nhớ.
- Mọi trường số từ mạng (`bi`, `preamble_index`, `tc_rnti`, `position`) phải kiểm kiểu và miền giá trị: preamble 0..63, TC-RNTI 1..65519 theo TS 38.321 Bảng 7.1-1.

### Bẫy dữ liệu và lỗi
- Không dùng `random` toàn cục: cần một `random.Random` có seed để test lặp lại được.
- Giờ ảo và `slot_ms` = 0.5 không chia hết cho 1 ms. Chọn quy ước số nguyên và ghi vào PLAN.
- Hủy `ra-ContentionResolutionTimer` khi thắng. Nếu không, timer cũ sẽ đẩy UE đã CONNECTED về BACKOFF.
- Callback trong `LocalClock` chạy ngoài khóa clock, còn callback của `AirClient` chạy ở luồng nhận. Trạng thái của `UeRachController` bị hai luồng cùng đụng, nên cần một khóa nhỏ.
- `_prach_records` và bảng `tc_rnti` phải được dọn, không để phình mãi.

### Cách test (thêm vào `tests/test_t0_2b_air_rach.py`; dùng `LocalClock` đã `on_tick(0)` rồi gọi `on_tick(t)` để điều khiển giờ ảo, không dùng fallback hay `time.sleep` để chờ backoff)
- Không phát lại trước hạn backoff: tại `t = hạn − 1` có 0 Msg1, tại `t = hạn` có 1 Msg1 (giết H1, H2).
- 50 lần thua với BI ứng 60 ms: mọi độ trễ nằm trong [0, 60], có ít nhất 2 giá trị khác nhau. Chạy lại cùng seed ra cùng dãy (T02b-2).
- Hai UE không tranh chấp đều `CONNECTED` (P34). Hết ra-ContentionResolutionTimer thì vào backoff (P33). BI xấu không làm kẹt UE (P31).
- RAR chỉ tới UE đã gửi đúng preamble trong đúng slot; UE ở slot khác không nhận (giết H7, kiểm P35).
- Ngưỡng biên: đặt UE ở khoảng cách sao cho RSRP = −140.00 ± 0.005 dBm (tìm bằng chia đôi), kỳ vọng nhận; thêm 1 m thì không nhận (giết H3).
- Pathloss: d2D = 5 m cho cùng kết quả với 10 m (giết H4). PL_LOS tại 100 m và 1000 m so với tính tay theo TR 38.901, sai số < 0.01 dB (giết H5, H6).
- Khung dài hơn giới hạn thì kết nối bị đóng, Air vẫn phục vụ client khác (giết H12). Bản tin hỏng không làm điếc kết nối (P36).
- Một UE không đọc socket không chặn Msg1 của UE khác (P38). Kết nối lại cùng `entity_id` vẫn nhận quảng bá (P37). eNB dùng thông số band 3 (P39).

### Xong là khi nào
- `review/t02e_probes.py`: P29 nhiều giá trị trong [0, 60]; P31 UE phát lại; P32 preamble/slot không cố định; P33 vào backoff; P34 cả hai `CONNECTED`; P35 RAR thứ hai chỉ tới ue3; P36 đăng ký được, không luồng chết; P37 `True`, nhận 1 MIB; P38 gNB nhận `True`; P39 −109.10 dBm; P40 (1200.0, 0.0); P41 0 bản.
- `review/t02e_mutations.py` → 12/12.
- `pytest tests/ -q` xanh, dưới 40 s. Các script t02a..t02d vẫn như Review 10 mục 2.
- REVIEW_REQUEST dán `git log -3` và `git status` chạy **sau** khi commit.

## 5. Prompt dán sang Antigravity

```text
Đọc Emu5G/REVIEW_LOG.md, mục "Review 10". Kết luận: phần T0.2a bổ sung và PLAN §8.3 ĐẠT; T0.2b CHƯA ĐẠT.
Không push, không amend, không sửa file trong review/. Làm trong 1 commit "fix(radio): T0.2b theo Review 10".

Sửa theo bảng mục 3 và hướng dẫn mục 4, thứ tự ưu tiên:
1 T02b-1 Msg4 chỉ tới UE đã nhận RAR có cùng TC-RNTI; UE bỏ Msg4 khác tc_rnti (P34: cả hai CONNECTED).
2 T02b-2/7 BI nằm trong Msg2 (TS 38.321 Bảng 7.2-1); khi thua, UE chọn ngẫu nhiên đều [0, PREAMBLE_BACKOFF]
  bằng random.Random có seed từ radio_config; có ra-ContentionResolutionTimer qua LocalClock; BI xấu không làm
  kẹt UE; phát lại chọn preamble ngẫu nhiên, slot từ giờ ảo.
3 T02b-3 Không sendall khi giữ Air._lock (P38).
4 T02b-4/5/9 Bản tin hỏng không làm chết luồng; kết nối lại không bị xóa; chỉ gnb/enb được phát quảng bá,
  định danh lấy từ kết nối.
5 T02b-6 Air dùng clock để tính slot, không tin slot từ UE; dọn _prach_records.
6 T02b-8 RSRP dùng fc/prb/p_tx của đúng cell; vị trí gNB lấy từ radio_config khi không truyền.
7 T02b-10 Thêm test theo mục 4 "Cách test"; cập nhật số "kỳ vọng" trong TASKS T0.2b cho khớp.

Xong là khi: review/.venv/Scripts/python.exe review/t02e_probes.py ra đúng như mục 4 "Xong là khi nào";
review/t02e_mutations.py -> 12/12; pytest tests/ xanh < 40 s; t02a..t02d vẫn như cũ.
Báo nghiệm thu trong REVIEW_REQUEST.md: pytest tests/ -v, output nguyên văn t02e_probes và t02e_mutations,
git log -3 và git status (chạy SAU khi commit). Dừng chờ review.
```
