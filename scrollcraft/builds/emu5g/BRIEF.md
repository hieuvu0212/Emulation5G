# BRIEF.md — Emu5G Public Web Showcase (`site/index.html`)

**Creative Authority:** User-directed via interactive scope/aesthetic/deploy selection (Precision RF Lab Dark Instrument + Light Toggle, Scroll-Craft Showcase + Live Interactive Static Demo on GitHub Pages).

## The Eight Brief Decisions
1. **Vibe:** Calibrated RF spectrum analyzer meets live 3GPP protocol probe. References: Keysight PathWave Signal Studio, Rohde & Schwarz CMW500 test bench, Wireshark packet dissector tree, Swiss technical instrument schematics.
2. **Scroll Journey (5 stages):**
   - Stage 1 (Live Workbench Open): Visitor enters directly into an active RF topology workbench showing 5G SA + 4G EPC nodes on a coordinate canvas with live packet pulse and protocol tabs.
   - Stage 2 (5G SA Core & VoNR 5QI=1): Scroll drives a real 5G Registration -> PDU Session -> VoNR QoS Flow 5QI=1 packet trace (`NGAP`, `NAS-5GS`, `PFCP`, `GTP-U/SIP`).
   - Stage 3 (Inter-RAT EPS Fallback & EN-DC Option 3x): Split protocol comparison showing 5GS->EPS N26 Handover (`GTPv2-C 133..136`, `MobilityFromNRCommand`) and 4G+5G Dual Connectivity (`SgNBAdditionRequest`, `derive_s_kgnb`).
   - Stage 4 (Autonomous Radio & MDT Verification): Live RF propagation & Logged MDT RSRP spatial grid paired with real `tshark` 0-malformed / 0-bad-CRC32c wire proof.
   - Stage 5 (Interactive Scenario Launcher / Close): Actual operable console where the visitor picks any of the 6 verified 3GPP scenarios to launch directly inside the Interactive Static Studio (`studio.html?scenario=...`) or copies the exact `pytest` / `tshark` command.
3. **Energy Curve:** Measured, steady telemetry at open -> rising precision through VoNR & Inter-RAT handover -> sharp technical peak at the live RF + Hex Frame Dissector -> calm, utilitarian resolution at the interactive scenario launcher.
4. **Feeling Curve & Peak:**
   - Stage 1: Immediate trust ("this is a real protocol instrument, not a slide deck") — real coordinate canvas + live status bar on frame 1.
   - Stage 2: Clarity ("every 5G message maps to real bytes and 3GPP sections") — synchronized node path + real decoded ASN.1 fields.
   - Stage 3 (**PEAK**): Technical awe ("it actually bridges 5G SA, 4G EPC, N26 GTPv2-C, and EN-DC on real sockets") — largest scroll span; scrolling scrubs the multi-RAT signaling handoff in real time across 15 network functions while illuminating live wire bytes.
   - Stage 4: Confidence ("zero malformed frames in Wireshark, verified by 522 tests") — verbatim tshark filter verification and interactive RSRP/MDT plane.
   - Stage 5: Agency ("I can run it in my browser right now or pull the repo") — live scenario selector + command copy + direct Studio entry.
   - **Tell-someone sentence:** "It's the 5G/4G protocol studio where scrolling literally scrubs real 3GPP packets across gNB, AMF, SMF, UPF, and EPC with live hex dissection, and then lets you drag UEs yourself."
5. **Signature Move:** **Scroll-as-Playhead Live 3GPP Protocol Trace Rail & Hex Frame Scrubber** — a persistent bottom instrument rail synced to scroll progress (`--sc-p`) that stamps every 3GPP message passed (color-coded by Uu / N2 / SBI / N3-N4 / S1-MME), updates the live active interface path, renders the authentic 16-byte Wireshark-style hex dump and Vietnamese 3GPP decode explanation for the current frame, and lets the visitor click any stamped packet marker to inspect or jump directly.
6. **Aesthetic Family:** **Dense / Technical Instrument** (calibrated dark `#0B0F14` default + Swiss light `#EEF2F6` toggle via single instrument theme switch).
7. **Structure:** **Grammar 2.3 — Live Surface** (distinct operable instrument views unified by real app chrome, zero marketing fluff, zero full-bleed stock photography, zero `scrub` video, zero `magnet`/`spotlight`).
8. **Assets:** Real Emu5G protocol trace records extracted directly from verified `.pcapng` outputs, real `data/explanations_5g.json` & `data/explanations_4g.json` entries, pure HTML5 Canvas RF propagation rendering, and custom uniform-stroke inline SVG schematics. Zero invented statistics.
