# Emu5G — Product Context (`PRODUCT.md`)

## What Emu5G Is
Emu5G is a real-socket 5G SA (3GPP Release 16) and 4G LTE EPC protocol emulation and signaling visualization studio written in Python 3.12. Unlike discrete-event simulators, Emu5G runs independent network function processes (UE, gNB, eNB, en-gNB, AMF, AUSF, UDM, SMF, UPF, PCF, MME, SGW, PGW, HSS, PCRF, P-CSCF, AirProcess) communicating over loopback TCP/UDP/HTTP sockets with genuine 3GPP cryptography (Milenage, KDF TS 33.501/33.401, 128-NIA2/NEA2), ASN.1 PER/UPER encoding via `pycrate`, and Wireshark/tshark-verified `.pcapng` capture (0 malformed frames, valid SCTP CRC32c).

## Users & Usage Scene
- **Primary users:** Telecom R&D engineers, 5G/4G protocol learners, and university/Viettel engineering interns studying 3GPP signaling procedures, RF mobility, and packet-level wire dissection.
- **Usage environment:** Desktop dual-monitor engineering workstations (often in dark IDE/lab environments) and academic presentations/thesis screenshots (requiring a clean Light mode toggle and white-ground SVG/PNG sequence exports).
- **Primary tasks:**
  1. Operate the real-time RF Simulation Map (add/drag gNB/eNB/UE, toggle RSRP heatmap and MDT RSRP points, run/pause/step the virtual clock, set UE waypoints).
  2. Inspect clustered 3GPP Procedures (Registration, PDU Session, Xn/N2/X2/S1 Handover, VoLTE, VoNR 5QI=1, EPS Fallback, EN-DC Option 3x, Logged MDT) with decode trees, 16-byte Wireshark-style hex dumps, and Vietnamese 3GPP explanations.
  3. Trace live signaling on the Sequence Diagram and export technical SVG/PNG diagrams.
  4. Explore verified 3GPP call flows directly on the public web showcase (`site/`) without installing Python locally.

## Product Truth & Real Verified Metrics
- **522** passing automated tests (`0` RuntimeWarning, `0` PytestUnraisableExceptionWarning).
- **0** Wireshark `_ws.malformed` frames and **0** bad SCTP CRC32c checksums across all captured real-socket `.pcapng` traces.
- **285** mapped 3GPP signaling messages and events with Vietnamese protocol explanations (`data/explanations_5g.json`, `data/explanations_4g.json`).
- **15+** independent 5G SA & 4G EPC network functions over real loopback sockets (`127.0.0.x`).

## Hard Constraints
- `emu5g/web/static/*` MUST remain **100% air-gapped / offline** (`0` external `http://` or `https://` URLs — enforced by `tests/test_t9_2_map_ui.py::test_1_zero_external_dependency_audit`).
- All existing DOM IDs, JS hooks (`window.simMap`, `window.procInspector`, `SimulationMap`, `worldToScreen`, `screenToWorld`, `update_ue_position`, `renderHeatmap`), CSS selectors (`#sim-map-canvas`, `.map-toolbar`, `.map-legend`), and Vietnamese core labels (`Emu5G`, `Tiếp (Step)`) MUST remain intact.
- Loopback-only binding remains the strict security default in `EmuWebApp`; public cloud binding (`0.0.0.0:$PORT`) is opt-in only via explicit flag/environment variable.
