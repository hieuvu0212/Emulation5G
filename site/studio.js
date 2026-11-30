/* Emu5G Interactive Static RF Studio (100% Client-Side on GitHub Pages)
   Viettel Vietnam Bands ONLY: 5G NR (n41 2.55GHz, n28 700MHz) & 4G LTE (B3, B1, B8, B28)
   Authentic 3GPP Radio Modes:
     - 5G SA: RF Scan -> 5G SSB Beam Sweeping (SSB #0..#7) -> PSS/SSS -> PCI -> PBCH MIB -> SIB1 -> Beam-matched RACH (fallback 4G if no gNB)
     - 5G NSA (EN-DC): Mandatory 4G LTE Master eNB Anchor FIRST -> On-demand 5G SCG Addition (Event B1 + SSB Beam + X2AP SgNB Addition)
     - 4G LTE Only: Strictly scans/camps on 4G eNB only (ignores 5G gNB even if closer/stronger)
*/
(function () {
  const SCENARIOS = window.EMU5G_SCENARIOS || {};
  const VIETTEL_BANDS = window.EMU5G_VIETTEL_BANDS || [
    { id: "n41", rat: "gnb", label: "5G gNB · n41 (2.55 GHz TDD · 100 MHz)", band: "n41", fc_ghz: 2.55, arfcn: 510000, tx_power_dbm: 46.0 },
    { id: "n28", rat: "gnb", label: "5G gNB · n28 (700 MHz FDD · 10 MHz)", band: "n28", fc_ghz: 0.773, arfcn: 154600, tx_power_dbm: 43.0 },
    { id: "b3",  rat: "enb", label: "4G eNB · B3 (1.835 GHz FDD · 20 MHz)", band: "B3",  fc_ghz: 1.835, arfcn: 1500,   tx_power_dbm: 46.0 },
    { id: "b1",  rat: "enb", label: "4G eNB · B1 (2.14 GHz FDD · 20 MHz)",  band: "B1",  fc_ghz: 2.14,  arfcn: 300,    tx_power_dbm: 46.0 },
    { id: "b8",  rat: "enb", label: "4G eNB · B8 (945 MHz FDD · 10 MHz)",   band: "B8",  fc_ghz: 0.945, arfcn: 3650,   tx_power_dbm: 43.0 },
    { id: "b28", rat: "enb", label: "4G eNB · B28 (773 MHz FDD · 10 MHz)",  band: "B28", fc_ghz: 0.773, arfcn: 9360,   tx_power_dbm: 43.0 }
  ];
  const MODE_LABELS = {
    sa: "5G SA (SSB Beam)",
    nsa: "5G NSA (EN-DC)",
    lte_only: "4G LTE Only"
  };
  const SVG_NS = "http://www.w3.org/2000/svg";
  const Q_RXLEVMIN_DBM = -120.0;
  const B1_THRESHOLD_DBM = -115.0;
  const NUM_SSB_BEAMS = 8;

  let currentTab = "map";
  let activeScenarioId = "power_on";
  let releasedCount = 0;
  let autoTimer = null;

  let cells = [];
  let ues = [];
  let mdtLogs = [];
  let allEvents = [];
  let selectedEntity = null;
  let activeUeId = null;
  let scanReportsByUe = {};
  let noticeMessage = "";

  // Map camera
  let panX = 0, panY = 0, scale = 1.15;
  let showHeatmap = false;
  let showMdt = true;
  let isDragging = false, isPanning = false, dragTarget = null;
  let dragStartScreen = [0, 0], dragStartWorld = [0, 0];

  const canvas = document.getElementById("sim-map-canvas");
  const ctx = canvas ? canvas.getContext("2d") : null;
  let viewW = 1000, viewH = 620;

  function isDark() {
    return (document.documentElement.getAttribute("data-theme") || "light") === "dark";
  }

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function calcRsrpUma(distM, ptxDbm, fcGhz) {
    const d3d = Math.max(10, Math.hypot(distM, 23.5));
    const pl = 28.0 + 22.0 * Math.log10(d3d) + 20.0 * Math.log10(fcGhz);
    return ptxDbm - pl - 22.0;
  }

  function computeSsbBeams(cell, uePos, baseRsrp) {
    const dx = uePos[0] - cell.pos[0];
    const dy = uePos[1] - cell.pos[1];
    const angleDeg = (Math.abs(dx) < 1e-6 && Math.abs(dy) < 1e-6)
      ? 22.5
      : ((Math.atan2(dy, dx) * 180 / Math.PI) + 360) % 360;
    const sector = 360 / NUM_SSB_BEAMS; // 45 deg per SSB beam
    const beams = [];
    for (let k = 0; k < NUM_SSB_BEAMS; k++) {
      const center = k * sector + sector / 2;
      let diff = Math.abs(angleDeg - center);
      if (diff > 180) diff = 360 - diff;
      // Directional beamforming pattern: main lobe (+3 dB) vs off-axis rolloff
      let gainDb;
      if (diff <= 22.5) gainDb = 3.0 - (diff / 22.5) * 2.5;
      else if (diff <= 67.5) gainDb = -4.5 - ((diff - 22.5) / 45.0) * 5.5;
      else gainDb = -12.0 - Math.min(6.0, (diff - 67.5) / 30.0);
      beams.push({ idx: k, centerDeg: center, rsrp: baseRsrp + gainDb });
    }
    const sorted = beams.slice().sort((a, b) => b.rsrp - a.rsrp);
    return {
      angleDeg: angleDeg,
      bestIdx: sorted[0].idx,
      bestRsrp: sorted[0].rsrp,
      topBeams: sorted.slice(0, 3),
      allBeams: beams
    };
  }

  function formatHexDump(hexStr) {
    const clean = (hexStr || "").replace(/[^0-9a-fA-F]/g, "");
    if (!clean) return "-";
    const lines = [];
    for (let off = 0; off < clean.length; off += 32) {
      const slice = clean.slice(off, off + 32);
      const bytes = [];
      let ascii = "";
      for (let i = 0; i < slice.length; i += 2) {
        const b = slice.slice(i, i + 2);
        bytes.push(b);
        const code = parseInt(b, 16);
        ascii += (code >= 32 && code <= 126) ? String.fromCharCode(code) : ".";
      }
      lines.push(`${(off / 2).toString(16).padStart(4, "0")}  ${bytes.join(" ").padEnd(47, " ")}  |${ascii}|`);
    }
    return lines.join("\n");
  }

  function computeRfScanForUe(ue) {
    const mode = ue.mode || "sa";
    const measured = cells.map((c) => {
      const dist = Math.hypot(ue.pos[0] - c.pos[0], ue.pos[1] - c.pos[1]);
      const baseRsrp = calcRsrpUma(dist, c.tx_power_dbm || 46.0, c.fc_ghz || 2.55);
      const isGnb = (c.cell_type || "gnb") === "gnb";
      const ssb = isGnb ? computeSsbBeams(c, ue.pos, baseRsrp) : null;
      const effRsrp = isGnb ? ssb.bestRsrp : baseRsrp;
      const nid1 = Math.floor(c.pci / 3);
      const nid2 = c.pci % 3;
      let status = "eligible";
      if (mode === "lte_only" && isGnb) status = "ignored";
      else if (mode === "nsa" && isGnb) status = "scg_candidate";
      return {
        cell: c,
        isGnb: isGnb,
        dist: dist,
        rsrp: effRsrp,
        baseRsrp: baseRsrp,
        ssb: ssb,
        nid1: nid1,
        nid2: nid2,
        derivedPci: 3 * nid1 + nid2,
        srxlev: effRsrp - Q_RXLEVMIN_DBM,
        status: status
      };
    });
    measured.sort((a, b) => b.rsrp - a.rsrp);

    const gnbs = measured.filter((m) => m.isGnb);
    const enbs = measured.filter((m) => !m.isGnb);

    let strongest = null;
    let fallbackReason = null;
    let scgBest = gnbs.length ? gnbs[0] : null;

    if (mode === "lte_only") {
      strongest = enbs.length ? enbs[0] : null;
      if (!strongest) fallbackReason = "UE chỉ hỗ trợ 4G LTE nhưng không có trạm eNB (B3/B1/B8/B28) gần đây (bỏ qua trạm 5G gNB).";
    } else if (mode === "nsa") {
      strongest = enbs.length ? enbs[0] : null;
      if (!strongest) fallbackReason = "5G NSA (EN-DC) bắt buộc UE phải bắt vào trạm 4G eNB Anchor trước; hiện không có 4G eNB trên bản đồ.";
    } else {
      // 5G SA: prefer reachable 5G gNB (Srxlev > 0) with SSB Beam Sweeping; fallback to 4G eNB if no gNB nearby
      if (gnbs.length && gnbs[0].srxlev > 0) {
        strongest = gnbs[0];
      } else if (enbs.length) {
        strongest = enbs[0];
        fallbackReason = "Không có trạm 5G gNB đạt ngưỡng gần đây -> UE 5G SA tự fallback xuống 4G LTE eNB.";
      } else if (gnbs.length) {
        strongest = gnbs[0];
      }
    }

    return {
      ueId: ue.id,
      mode: mode,
      pos: [ue.pos[0], ue.pos[1]],
      ranked: measured,
      strongest: strongest,
      scgBest: scgBest,
      fallbackReason: fallbackReason
    };
  }

  function recomputeRfForUes(silent) {
    ues.forEach((ue) => {
      const scan = computeRfScanForUe(ue);
      const best = scan.strongest;
      const prevPci = ue.serving_cell;

      if (!best) {
        ue.serving_cell = null;
        ue.secondary_cell = null;
        ue.ssb_beam_idx = null;
        ue.rsrp_dbm = -140.0;
        ue.state = ue.mode === "nsa" ? "NO_LTE_ANCHOR (NSA)" : "NO_SERVICE (LTE Only)";
        if (scanReportsByUe[ue.id]) scanReportsByUe[ue.id] = scan;
        return;
      }

      ue.rsrp_dbm = best.rsrp;
      ue.serving_cell = best.cell.pci;

      if (ue.mode === "sa") {
        ue.secondary_cell = null;
        ue.ssb_beam_idx = best.isGnb ? best.ssb.bestIdx : null;
        if (!best.isGnb) {
          ue.state = "CAMPED_ON_LTE (SA Fallback)";
        } else if (ue.state.startsWith("NO_") || ue.state.includes("LTE")) {
          ue.state = `RRC_CONNECTED (5G SA · SSB #${best.ssb.bestIdx})`;
        }
      } else if (ue.mode === "lte_only") {
        ue.secondary_cell = null;
        ue.ssb_beam_idx = null;
        if (ue.state.startsWith("NO_") || ue.state.includes("5G") || ue.state.includes("SSB")) {
          ue.state = "RRC_CONNECTED (4G LTE Only)";
        }
      } else if (ue.mode === "nsa") {
        // Maintain active 5G SCG ONLY if user already activated it AND gNB is still in Event B1 range
        if (ue.secondary_cell !== null && ue.secondary_cell !== undefined) {
          const activeScg = scan.ranked.find((r) => r.isGnb && r.cell.pci === ue.secondary_cell);
          if (activeScg && activeScg.rsrp >= B1_THRESHOLD_DBM) {
            ue.ssb_beam_idx = activeScg.ssb.bestIdx;
            ue.state = `EN-DC DUAL ACTIVE (4G+5G · SSB #${activeScg.ssb.bestIdx})`;
          } else {
            ue.secondary_cell = null;
            ue.ssb_beam_idx = null;
            ue.state = "RRC_CONNECTED (LTE Anchor · SCG Released)";
          }
        } else {
          ue.ssb_beam_idx = null;
          if (ue.state.startsWith("NO_") || ue.state.includes("SA") || ue.state.includes("SSB")) {
            ue.state = "RRC_CONNECTED (LTE Anchor · Chưa gắn 5G)";
          }
        }
      }

      if (scanReportsByUe[ue.id]) {
        scanReportsByUe[ue.id] = scan;
      }

      if (!silent && prevPci !== null && prevPci !== undefined && prevPci !== best.cell.pci) {
        const nextSeq = allEvents.length + 1;
        const beamNote = best.isGnb ? ` · Best SSB #${best.ssb.bestIdx}` : "";
        allEvents.push({
          seq: nextSeq,
          ts_ms: (allEvents[allEvents.length - 1]?.ts_ms || 0) + 40,
          kind: "msg",
          src: "UE",
          dst: best.cell.id.toUpperCase(),
          interface: "Uu",
          protocol: best.isGnb ? "NR-RRC" : "LTE-RRC",
          name: `Event A3 Handover (${ue.id} [${(ue.mode || "sa").toUpperCase()}]: PCI ${prevPci} -> PCI ${best.cell.pci} · ${best.cell.band}${beamNote})`,
          clause: best.isGnb ? "TS 38.331 Event A3" : "TS 36.331 Event A3",
          raw_hex: "08010045" + best.cell.pci.toString(16).padStart(2, "0") + "4c",
          decode_tree: {
            "EventA3": {
              "UE": ue.id,
              "Mode": MODE_LABELS[ue.mode || "sa"],
              "OldPCI": prevPci,
              "NewCell": best.cell.id.toUpperCase(),
              "Band": `${best.cell.band} (${best.cell.fc_ghz} GHz)`,
              "NewPCI": best.cell.pci,
              "SSB_Beam": best.isGnb ? `SSB #${best.ssb.bestIdx}` : "N/A (LTE CRS)",
              "MeasuredRSRP_dBm": Number(best.rsrp.toFixed(1)),
              "UEPosition_m": ue.pos
            }
          },
          explanation: `${ue.id} (${MODE_LABELS[ue.mode || "sa"]}) di chuyển tới (${ue.pos[0]}, ${ue.pos[1]}) m, RSRP từ ${best.cell.id.toUpperCase()} (${best.cell.band}, PCI ${best.cell.pci}${beamNote}) đạt ${best.rsrp.toFixed(1)} dBm mạnh hơn cell cũ PCI ${prevPci}.`
        });
        releasedCount = allEvents.length;
        updateClockBadge();
        renderProcedures();
        if (currentTab === "sequence") renderSequenceDiagram();
      }
    });
    updateNsaButtonState();
  }

  function runRfScanForActiveUe(appendEvent) {
    const ue = ues.find((x) => x.id === activeUeId) || ues[0];
    if (!ue) return;
    noticeMessage = "";
    const scan = computeRfScanForUe(ue);
    scanReportsByUe[ue.id] = scan;
    selectedEntity = { type: "ue", id: ue.id };
    activeUeId = ue.id;
    syncUeDropdownSelection();
    recomputeRfForUes(true);

    if (scan.strongest && appendEvent) {
      const b = scan.strongest;
      const nextSeq = allEvents.length + 1;
      const is5g = b.isGnb;
      const stepName = is5g
        ? `RF Scan [${ue.mode.toUpperCase()}] -> ${b.cell.id.toUpperCase()} (${b.cell.band}) -> SSB Beam #${b.ssb.bestIdx} -> PSS/SSS PCI=${b.derivedPci} -> MIB/SIB1`
        : `RF Scan [${ue.mode.toUpperCase()}] -> 4G ${b.cell.id.toUpperCase()} (${b.cell.band}) -> LTE PSS/SSS PCI=${b.derivedPci} -> MIB/SIB1/SIB2`;

      const tree = {
        "UE_Mode": MODE_LABELS[ue.mode || "sa"],
        "Step1_RF_Frequency_Scan": scan.ranked.map((r, idx) => ({
          Rank: idx + 1,
          Cell: r.cell.id.toUpperCase(),
          Band: `${r.cell.band} (${r.cell.fc_ghz} GHz)`,
          Distance_m: Number(r.dist.toFixed(1)),
          RSRP_dBm: Number(r.rsrp.toFixed(1)),
          Status: r.status
        }))
      };
      if (is5g) {
        tree["Step2_5G_SSB_Beam_Sweeping"] = {
          "Azimuth_deg": Number(b.ssb.angleDeg.toFixed(1)),
          "BestBeam": `SSB #${b.ssb.bestIdx}`,
          "Top3_Beams": b.ssb.topBeams.map((bm) => `SSB#${bm.idx}: ${bm.rsrp.toFixed(1)} dBm`)
        };
      }
      tree["Step3_PSS_SSS_PCI"] = {
        "N_ID_1": b.nid1,
        "N_ID_2": b.nid2,
        "Formula": `PCI = 3 * ${b.nid1} + ${b.nid2} = ${b.derivedPci}`
      };
      tree["Step4_MIB_SIB1"] = {
        "PBCH_MIB": is5g ? `Decoded using PCI=${b.derivedPci} & SSB#${b.ssb.bestIdx}` : `Decoded using PCI=${b.derivedPci} (LTE CRS)`,
        "PLMN": "452-04 (Viettel)",
        "Srxlev_dB": Number(b.srxlev.toFixed(1)),
        "NextStep": ue.mode === "nsa"
          ? "Bám 4G Anchor xong -> Bấm '+ Gắn 5G SCG (NSA)' khi cần thêm 5G"
          : (is5g ? `Phát PRACH Msg1 khớp khe RO của SSB #${b.ssb.bestIdx}` : "Phát 4G LTE RACH Msg1-4")
      };

      allEvents.push({
        seq: nextSeq,
        ts_ms: (allEvents[allEvents.length - 1]?.ts_ms || 0) + 15,
        kind: "msg",
        src: "Air",
        dst: "UE",
        interface: "Uu",
        protocol: is5g ? "NR-PHY (SSB Beam + RF Scan)" : "LTE-PHY (RF Scan)",
        ue_rrc: ue.state,
        ue_mm: ue.fgmm_state,
        name: stepName,
        clause: is5g ? "TS 38.211 §7.4.3 / TS 38.304" : "TS 36.211 §6.11 / TS 36.304",
        raw_hex: "53534208" + (is5g ? b.ssb.bestIdx.toString(16).padStart(2, "0") : "00") + b.derivedPci.toString(16).padStart(4, "0"),
        decode_tree: tree,
        explanation: is5g
          ? `${ue.id} (chế độ ${MODE_LABELS[ue.mode]}) quét băng tần chọn 5G ${b.cell.id.toUpperCase()} (${b.cell.band}), bắt chùm tia SSB Beam #${b.ssb.bestIdx} (${b.rsrp.toFixed(1)} dBm), giải mã PSS/SSS suy ra PCI=${b.derivedPci}, đọc MIB rồi SIB1 (Srxlev=${b.srxlev.toFixed(1)} dB > 0).`
          : `${ue.id} (chế độ ${MODE_LABELS[ue.mode]}) quét băng tần chọn 4G ${b.cell.id.toUpperCase()} (${b.cell.band}, ${b.rsrp.toFixed(1)} dBm), giải mã LTE PSS/SSS suy ra PCI=${b.derivedPci}, đọc MIB & SIB1/SIB2.${ue.mode === "nsa" ? " Đang neo trên 4G Master eNB, sẵn sàng gắn thêm 5G SCG khi cần!" : ""}`
      });
      releasedCount = allEvents.length;
      updateClockBadge();
      renderProcedures();
      if (currentTab === "sequence") renderSequenceDiagram();
    }

    updateEntityPanel();
    updateNsaButtonState();
    renderMap();
  }

  function toggleNsaScg() {
    const ue = ues.find((x) => x.id === activeUeId) || ues[0];
    if (!ue) return;
    noticeMessage = "";

    if ((ue.mode || "sa") !== "nsa") {
      noticeMessage = `Nút Gắn 5G SCG chỉ áp dụng cho UE chế độ 5G NSA (EN-DC). Hiện tại ${ue.id} đang ở chế độ ${MODE_LABELS[ue.mode || "sa"]}. Hãy chuyển chế độ sang "5G NSA" trước.`;
      selectedEntity = { type: "ue", id: ue.id };
      updateEntityPanel();
      return;
    }

    // Release active 5G SCG if already attached
    if (ue.secondary_cell !== null && ue.secondary_cell !== undefined) {
      const oldScg = ue.secondary_cell;
      ue.secondary_cell = null;
      ue.ssb_beam_idx = null;
      ue.state = "RRC_CONNECTED (LTE Anchor Only)";
      ue.fgmm_state = "EMM-REGISTERED (NSA Ready)";
      const nextSeq = allEvents.length + 1;
      allEvents.push({
        seq: nextSeq,
        ts_ms: (allEvents[allEvents.length - 1]?.ts_ms || 0) + 30,
        kind: "msg",
        src: "MeNB",
        dst: "SgNB",
        interface: "X2",
        protocol: "X2AP",
        name: `X2AP SgNBReleaseRequest (${ue.id} thả nhánh phụ 5G PCI=${oldScg} -> về lại 4G Anchor)`,
        clause: "TS 36.423 §8.7.4",
        raw_hex: "001d002000000100",
        decode_tree: { "X2AP": { "Procedure": "SgNB Release", "ReleasedSCG_PCI": oldScg, "RemainingAnchor": `LTE PCI ${ue.serving_cell}` } },
        explanation: `Khi hết nhu cầu dữ liệu tốc độ cao, Master eNB giải phóng trạm phụ 5G (PCI ${oldScg}); ${ue.id} tiếp tục duy trì kết nối ổn định trên 4G LTE Anchor.`
      });
      releasedCount = allEvents.length;
      updateClockBadge();
      renderProcedures();
      if (currentTab === "sequence") renderSequenceDiagram();
      updateEntityPanel();
      updateNsaButtonState();
      renderMap();
      return;
    }

    // Attach 5G SCG: MUST have 4G eNB Anchor FIRST!
    const anchor = cells.find((c) => c.pci === ue.serving_cell && c.cell_type === "enb");
    if (!anchor) {
      noticeMessage = `5G NSA bắt buộc UE phải bắt vào trạm 4G eNB (B3/B1/B8/B28) làm Master Anchor trước! Hãy bấm "+ Thêm trạm" với băng tần 4G eNB trước khi gắn thêm 5G SCG.`;
      selectedEntity = { type: "ue", id: ue.id };
      updateEntityPanel();
      return;
    }

    const scan = computeRfScanForUe(ue);
    scanReportsByUe[ue.id] = scan;
    const bestGnb = scan.scgBest;
    if (!bestGnb || bestGnb.rsrp < B1_THRESHOLD_DBM) {
      noticeMessage = `Không tìm thấy trạm 5G gNB (n41 / n28) đạt ngưỡng Event B1 (>= ${B1_THRESHOLD_DBM} dBm) gần ${ue.id}. Hãy thêm trạm 5G n41/n28 hoặc kéo UE lại gần trạm 5G.`;
      selectedEntity = { type: "ue", id: ue.id };
      updateEntityPanel();
      return;
    }

    // Perform authentic NSA 5G SCG Addition: Event B1 -> SSB Beam Sweeping -> X2AP SgNB Addition -> CF-RACH!
    ue.secondary_cell = bestGnb.cell.pci;
    ue.ssb_beam_idx = bestGnb.ssb.bestIdx;
    ue.state = `EN-DC DUAL ACTIVE (4G+5G · SSB #${bestGnb.ssb.bestIdx})`;
    ue.fgmm_state = "EMM-REGISTERED (NSA 4G+5G)";

    const nextSeq = allEvents.length + 1;
    allEvents.push({
      seq: nextSeq,
      ts_ms: (allEvents[allEvents.length - 1]?.ts_ms || 0) + 35,
      kind: "msg",
      src: anchor.id.toUpperCase(),
      dst: bestGnb.cell.id.toUpperCase(),
      interface: "X2",
      protocol: "X2AP / NR-PHY (NSA EN-DC)",
      ue_rrc: ue.state,
      ue_mm: ue.fgmm_state,
      name: `NSA Thêm 5G SCG (${ue.id}): Event B1 -> SSB #${bestGnb.ssb.bestIdx} (PCI=${bestGnb.derivedPci}, ${bestGnb.cell.band}) -> X2AP SgNB Addition -> CF-RACH`,
      clause: "TS 36.423 §8.7.1 / TS 37.340 / TS 38.211",
      raw_hex: "001b006c" + bestGnb.ssb.bestIdx.toString(16).padStart(2, "0") + bestGnb.derivedPci.toString(16).padStart(4, "0"),
      decode_tree: {
        "MasterNode_4G": `${anchor.id.toUpperCase()} (${anchor.band}, PCI=${anchor.pci})`,
        "SecondaryNode_5G": `${bestGnb.cell.id.toUpperCase()} (${bestGnb.cell.band}, PCI=${bestGnb.derivedPci})`,
        "SSB_Beam_Sweeping": {
          "BestBeam": `SSB #${bestGnb.ssb.bestIdx}`,
          "SS_RSRP_dBm": Number(bestGnb.rsrp.toFixed(1)),
          "PSS_SSS": `3 * ${bestGnb.nid1} + ${bestGnb.nid2} = ${bestGnb.derivedPci}`
        },
        "X2AP_Procedure": "Event B1 Report -> SgNBAdditionRequest (S-KgNB FC=0x1C) -> RRCReconfig [nr-Config-r15] -> CF-RACH on SSB -> Split Bearer Active"
      },
      explanation: `Từ trạm neo 4G ${anchor.id.toUpperCase()} (${anchor.band}), khi cần tăng tốc độ, ${ue.id} quét chùm tia SSB #${bestGnb.ssb.bestIdx} của 5G ${bestGnb.cell.id.toUpperCase()} (${bestGnb.cell.band}, RSRP=${bestGnb.rsrp.toFixed(1)} dBm), gửi Event B1 để MeNB chạy X2AP SgNB Addition ghép thêm nhánh phụ 5G Dual Connectivity!`
    });
    releasedCount = allEvents.length;
    updateClockBadge();
    renderProcedures();
    if (currentTab === "sequence") renderSequenceDiagram();

    selectedEntity = { type: "ue", id: ue.id };
    updateEntityPanel();
    updateNsaButtonState();
    renderMap();
  }

  function updateNsaButtonState() {
    const btn = document.getElementById("btn-nsa-scg");
    const modeSel = document.getElementById("select-ue-mode");
    const ue = ues.find((x) => x.id === activeUeId) || ues[0];
    if (ue && modeSel) {
      modeSel.value = ue.mode || "sa";
    }
    if (!btn) return;
    if (!ue || (ue.mode || "sa") !== "nsa") {
      btn.textContent = "+ Gắn 5G SCG (NSA)";
      btn.classList.remove("active");
      return;
    }
    if (ue.secondary_cell !== null && ue.secondary_cell !== undefined) {
      btn.textContent = `Thả 5G SCG (PCI ${ue.secondary_cell})`;
      btn.classList.add("active");
    } else {
      btn.textContent = "+ Gắn 5G SCG (NSA)";
      btn.classList.remove("active");
    }
  }

  function refreshUeDropdown() {
    const selUe = document.getElementById("select-active-ue");
    if (!selUe) return;
    selUe.innerHTML = "";
    if (!ues.length) {
      const opt = document.createElement("option");
      opt.value = "";
      opt.textContent = "-- Chưa có UE --";
      selUe.appendChild(opt);
      updateNsaButtonState();
      return;
    }
    ues.forEach((u) => {
      const opt = document.createElement("option");
      opt.value = u.id;
      const mTag = (u.mode || "sa").toUpperCase().replace("_ONLY", "");
      opt.textContent = `${u.id} [${mTag}] (${u.supi})`;
      selUe.appendChild(opt);
    });
    if (activeUeId && ues.some((u) => u.id === activeUeId)) {
      selUe.value = activeUeId;
    } else {
      activeUeId = ues[0].id;
      selUe.value = activeUeId;
    }
    updateNsaButtonState();
  }

  function syncUeDropdownSelection() {
    const selUe = document.getElementById("select-active-ue");
    if (selUe && activeUeId) {
      selUe.value = activeUeId;
    }
    updateNsaButtonState();
  }

  function addViettelCell() {
    const bandSel = document.getElementById("select-cell-band");
    const bandId = bandSel ? bandSel.value : "n41";
    const preset = VIETTEL_BANDS.find((b) => b.id === bandId) || VIETTEL_BANDS[0];

    const prefix = preset.rat === "enb" ? "enb" : "gnb";
    let idx = 1;
    while (cells.some((c) => c.id === `${prefix}${idx}`)) idx++;
    const newId = `${prefix}${idx}`;

    let pci = preset.rat === "enb" ? 101 : 1;
    while (cells.some((c) => c.pci === pci)) pci++;

    const slot = cells.length;
    const angle = (slot * 1.15) + 0.4;
    const radius = 140 + Math.floor(slot / 5) * 110;
    const nx = Math.round(panX + Math.cos(angle) * radius);
    const ny = Math.round(panY + Math.sin(angle) * radius);

    const newCell = {
      id: newId,
      cell_type: preset.rat,
      pci: pci,
      band: preset.band,
      fc_ghz: preset.fc_ghz,
      arfcn: preset.arfcn,
      pos: [nx, ny],
      tx_power_dbm: preset.tx_power_dbm
    };
    cells.push(newCell);
    selectedEntity = { type: "cell", id: newCell.id };
    noticeMessage = "";
    recomputeRfForUes(true);
    updateEntityPanel();
    renderMap();
  }

  function addViettelUe() {
    let idx = 1;
    while (ues.some((u) => u.id === `ue${idx}`)) idx++;
    const newId = `ue${idx}`;
    const supi = `imsi-45204${String(idx).padStart(10, "0")}`;
    const modeSel = document.getElementById("select-ue-mode");
    const mode = modeSel ? modeSel.value : "sa";

    const slot = ues.length;
    const angle = slot * 1.35 + 0.8;
    const radius = 65 + Math.floor(slot / 4) * 55;
    const nx = Math.round(panX + Math.cos(angle) * radius);
    const ny = Math.round(panY + Math.sin(angle) * radius);

    const newUe = {
      id: newId,
      mode: mode,
      supi: supi,
      pos: [nx, ny],
      state: "RF_FREQ_SCAN",
      fgmm_state: mode === "sa" ? "5GMM-DEREGISTERED" : "EMM-DEREGISTERED",
      serving_cell: null,
      secondary_cell: null,
      ssb_beam_idx: null,
      velocity: [0, 0],
      waypoints: []
    };
    ues.push(newUe);
    activeUeId = newUe.id;
    selectedEntity = { type: "ue", id: newUe.id };
    refreshUeDropdown();
    runRfScanForActiveUe(false);
  }

  function deleteSelectedEntity() {
    if (!selectedEntity) return;
    noticeMessage = "";
    if (selectedEntity.type === "cell") {
      cells = cells.filter((c) => c.id !== selectedEntity.id);
      selectedEntity = cells.length
        ? { type: "cell", id: cells[cells.length - 1].id }
        : (ues.length ? { type: "ue", id: ues[0].id } : null);
      recomputeRfForUes(true);
    } else if (selectedEntity.type === "ue") {
      const delId = selectedEntity.id;
      ues = ues.filter((u) => u.id !== delId);
      delete scanReportsByUe[delId];
      if (activeUeId === delId) {
        activeUeId = ues.length ? ues[0].id : null;
      }
      selectedEntity = activeUeId
        ? { type: "ue", id: activeUeId }
        : (cells.length ? { type: "cell", id: cells[0].id } : null);
      refreshUeDropdown();
    }
    updateEntityPanel();
    renderMap();
  }

  function worldToScreen(wx, wy) {
    return [viewW / 2 + (wx - panX) * scale, viewH / 2 - (wy - panY) * scale];
  }

  function screenToWorld(sx, sy) {
    return [panX + (sx - viewW / 2) / scale, panY - (sy - viewH / 2) / scale];
  }

  function resizeCanvas() {
    if (!canvas) return;
    const rect = canvas.parentElement.getBoundingClientRect();
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    viewW = Math.max(400, Math.floor(rect.width));
    viewH = Math.max(420, Math.floor(rect.height || 580));
    canvas.width = viewW * dpr;
    canvas.height = viewH * dpr;
    canvas.style.width = viewW + "px";
    canvas.style.height = viewH + "px";
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    renderMap();
  }

  function drawSsbBeamWedge(cell, beamIdx, dark) {
    if (beamIdx === null || beamIdx === undefined) return;
    const [cx, cy] = worldToScreen(cell.pos[0], cell.pos[1]);
    const radius = Math.max(42, 165 * scale);
    // Note: canvas Y goes downward while world Y goes upward -> negate angles!
    const sectorDeg = 360 / NUM_SSB_BEAMS;
    const startWorldRad = (beamIdx * sectorDeg) * Math.PI / 180;
    const endWorldRad = ((beamIdx + 1) * sectorDeg) * Math.PI / 180;
    const startCanvas = -endWorldRad;
    const endCanvas = -startWorldRad;

    ctx.save();
    ctx.beginPath();
    ctx.moveTo(cx, cy);
    ctx.arc(cx, cy, radius, startCanvas, endCanvas);
    ctx.closePath();
    ctx.fillStyle = dark ? "rgba(56, 189, 248, 0.16)" : "rgba(29, 78, 216, 0.13)";
    ctx.fill();
    ctx.strokeStyle = dark ? "rgba(56, 189, 248, 0.55)" : "rgba(29, 78, 216, 0.45)";
    ctx.lineWidth = 1.2;
    ctx.stroke();

    const midRad = (startCanvas + endCanvas) / 2;
    const lx = cx + Math.cos(midRad) * (radius * 0.68);
    const ly = cy + Math.sin(midRad) * (radius * 0.68);
    ctx.font = "600 10.5px Consolas, monospace";
    ctx.fillStyle = dark ? "#93C5FD" : "#1D4ED8";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(`SSB #${beamIdx}`, lx, ly);
    ctx.restore();
  }

  function renderMap() {
    if (!ctx) return;
    const dark = isDark();
    ctx.fillStyle = dark ? "#0B1017" : "#F8FAFC";
    ctx.fillRect(0, 0, viewW, viewH);

    // Live TR 38.901 UMa Heatmap
    if (showHeatmap && cells.length) {
      const cellPx = 18;
      for (let sy = 0; sy < viewH; sy += cellPx) {
        for (let sx = 0; sx < viewW; sx += cellPx) {
          const [wx, wy] = screenToWorld(sx + cellPx / 2, sy + cellPx / 2);
          let best = -200;
          for (let i = 0; i < cells.length; i++) {
            const c = cells[i];
            const r = calcRsrpUma(Math.hypot(wx - c.pos[0], wy - c.pos[1]), c.tx_power_dbm || 46.0, c.fc_ghz || 2.55);
            if (r > best) best = r;
          }
          if (best >= -80) ctx.fillStyle = "rgba(34, 197, 94, 0.16)";
          else if (best >= -95) ctx.fillStyle = "rgba(234, 179, 8, 0.14)";
          else if (best >= -110) ctx.fillStyle = "rgba(249, 115, 22, 0.13)";
          else ctx.fillStyle = "rgba(239, 68, 68, 0.10)";
          ctx.fillRect(sx, sy, cellPx, cellPx);
        }
      }
    }

    // Meter grid
    const step = scale < 0.4 ? 200 : 100;
    const [minX, maxY] = screenToWorld(0, 0);
    const [maxX, minY] = screenToWorld(viewW, viewH);
    ctx.save();
    for (let wx = Math.floor(minX / step) * step; wx <= Math.ceil(maxX / step) * step; wx += step) {
      const [sx] = worldToScreen(wx, 0);
      const axis = wx === 0;
      ctx.strokeStyle = axis ? (dark ? "#2D4057" : "#94A3B8") : (dark ? "#16202D" : "#E2E8F0");
      ctx.lineWidth = axis ? 1.2 : 0.6;
      ctx.beginPath(); ctx.moveTo(sx, 0); ctx.lineTo(sx, viewH); ctx.stroke();
      ctx.font = "10px Consolas, monospace";
      ctx.fillStyle = dark ? "#7D92AA" : "#475569";
      ctx.fillText(`${wx}m`, sx + 3, viewH - 8);
    }
    for (let wy = Math.floor(minY / step) * step; wy <= Math.ceil(maxY / step) * step; wy += step) {
      const [, sy] = worldToScreen(0, wy);
      const axis = wy === 0;
      ctx.strokeStyle = axis ? (dark ? "#2D4057" : "#94A3B8") : (dark ? "#16202D" : "#E2E8F0");
      ctx.lineWidth = axis ? 1.2 : 0.6;
      ctx.beginPath(); ctx.moveTo(0, sy); ctx.lineTo(viewW, sy); ctx.stroke();
      ctx.font = "10px Consolas, monospace";
      ctx.fillStyle = dark ? "#7D92AA" : "#475569";
      ctx.fillText(`${wy}m`, 5, sy - 4);
    }
    ctx.restore();

    // Active 5G SSB Beam Wedges (drawn underneath nodes & links for clean visual hierarchy)
    ues.forEach((u) => {
      if (u.ssb_beam_idx === null || u.ssb_beam_idx === undefined) return;
      const targetPci = (u.mode === "nsa" && u.secondary_cell !== null && u.secondary_cell !== undefined)
        ? u.secondary_cell
        : u.serving_cell;
      const gnb = cells.find((c) => c.pci === targetPci && (c.cell_type || "gnb") === "gnb");
      if (gnb) {
        drawSsbBeamWedge(gnb, u.ssb_beam_idx, dark);
      }
    });

    // MDT Layer
    if (showMdt) {
      mdtLogs.forEach((m) => {
        const [mx, my] = worldToScreen(m.x, m.y);
        const col = m.rsrp >= -80 ? "#22c55e" : m.rsrp >= -95 ? "#eab308" : m.rsrp >= -110 ? "#f97316" : "#ef4444";
        ctx.save();
        ctx.fillStyle = col;
        ctx.strokeStyle = dark ? "#0B1017" : "#0F172A";
        ctx.lineWidth = 1.4;
        ctx.beginPath();
        if (m.mdt_type === "logged") {
          ctx.moveTo(mx, my - 6.5); ctx.lineTo(mx + 6.5, my); ctx.lineTo(mx, my + 6.5); ctx.lineTo(mx - 6.5, my); ctx.closePath();
        } else {
          ctx.arc(mx, my, 6, 0, Math.PI * 2);
        }
        ctx.fill(); ctx.stroke();
        ctx.font = "600 10px Consolas, monospace";
        ctx.fillStyle = dark ? "#CBD5E1" : "#0F172A";
        ctx.fillText(`MDT[${m.mdt_type === "logged" ? "L" : "I"}] ${m.rsrp.toFixed(0)}dBm`, mx + 9, my + 3);
        ctx.restore();
      });
    }

    // Serving / Master Anchor Links + Secondary 5G SCG Links (NSA)
    ues.forEach((u) => {
      const [ux, uy] = worldToScreen(u.pos[0], u.pos[1]);
      const primary = cells.find((x) => x.pci === u.serving_cell);
      if (primary) {
        const [cx, cy] = worldToScreen(primary.pos[0], primary.pos[1]);
        ctx.save();
        ctx.setLineDash([5, 4]);
        ctx.strokeStyle = primary.cell_type === "enb"
          ? (dark ? "#34D399" : "#047857")
          : (dark ? "#38BDF8" : "#1D4ED8");
        ctx.lineWidth = 1.7;
        ctx.beginPath(); ctx.moveTo(ux, uy); ctx.lineTo(cx, cy); ctx.stroke();
        ctx.restore();
      }
      if (u.mode === "nsa" && u.secondary_cell !== null && u.secondary_cell !== undefined) {
        const scg = cells.find((x) => x.pci === u.secondary_cell);
        if (scg) {
          const [sx, sy] = worldToScreen(scg.pos[0], scg.pos[1]);
          ctx.save();
          ctx.setLineDash([7, 3]);
          ctx.strokeStyle = dark ? "#FB923C" : "#C2410C";
          ctx.lineWidth = 2.0;
          ctx.beginPath(); ctx.moveTo(ux, uy); ctx.lineTo(sx, sy); ctx.stroke();
          ctx.restore();
        }
      }
    });

    // Base Stations
    cells.forEach((c) => {
      const [cx, cy] = worldToScreen(c.pos[0], c.pos[1]);
      const col = c.cell_type === "enb" ? (dark ? "#34D399" : "#059669") : (dark ? "#38BDF8" : "#1D4ED8");
      ctx.save();
      ctx.strokeStyle = col;
      ctx.globalAlpha = 0.25;
      ctx.setLineDash([3, 5]);
      ctx.beginPath(); ctx.arc(cx, cy, Math.max(24, 180 * scale), 0, Math.PI * 2); ctx.stroke();
      ctx.restore();

      ctx.save();
      ctx.fillStyle = col;
      ctx.beginPath(); ctx.arc(cx, cy, 13, 0, Math.PI * 2); ctx.fill();
      ctx.strokeStyle = dark ? "#0B1017" : "#FFFFFF";
      ctx.lineWidth = 2; ctx.stroke();

      if (selectedEntity && selectedEntity.type === "cell" && selectedEntity.id === c.id) {
        ctx.strokeStyle = dark ? "#FB923C" : "#EA580C";
        ctx.lineWidth = 2.4;
        ctx.beginPath(); ctx.arc(cx, cy, 17, 0, Math.PI * 2); ctx.stroke();
      }

      ctx.strokeStyle = dark ? "#06131E" : "#FFFFFF";
      ctx.lineWidth = 1.6;
      ctx.beginPath();
      ctx.moveTo(cx, cy - 5); ctx.lineTo(cx, cy + 5);
      ctx.moveTo(cx - 4, cy + 5); ctx.lineTo(cx + 4, cy + 5);
      ctx.moveTo(cx - 4, cy - 3); ctx.lineTo(cx, cy - 5.5); ctx.lineTo(cx + 4, cy - 3);
      ctx.stroke();

      const lbl = `${c.id.toUpperCase()} · PCI ${c.pci} · ${c.band}`;
      ctx.font = "600 11px Consolas, monospace";
      const tw = ctx.measureText(lbl).width;
      ctx.fillStyle = dark ? "rgba(17,23,32,0.92)" : "rgba(255,255,255,0.94)";
      ctx.fillRect(cx - tw / 2 - 7, cy - 30, tw + 14, 18);
      ctx.strokeStyle = dark ? "#32455D" : "#CBD5E1";
      ctx.strokeRect(cx - tw / 2 - 7, cy - 30, tw + 14, 18);
      ctx.fillStyle = dark ? "#E6EDF5" : "#0F172A";
      ctx.textAlign = "center"; ctx.textBaseline = "middle";
      ctx.fillText(lbl, cx, cy - 21);
      ctx.restore();
    });

    // UEs
    ues.forEach((u) => {
      const [ux, uy] = worldToScreen(u.pos[0], u.pos[1]);
      ctx.save();
      const hasSignal = u.serving_cell !== null && u.serving_cell !== undefined;
      ctx.fillStyle = hasSignal ? (dark ? "#34D399" : "#059669") : (dark ? "#94A3B8" : "#6B7280");
      ctx.beginPath(); ctx.arc(ux, uy, 9.5, 0, Math.PI * 2); ctx.fill();
      ctx.strokeStyle = dark ? "#0B1017" : "#FFFFFF";
      ctx.lineWidth = 2; ctx.stroke();

      if ((selectedEntity && selectedEntity.type === "ue" && selectedEntity.id === u.id) || activeUeId === u.id) {
        ctx.strokeStyle = dark ? "#38BDF8" : "#1D4ED8";
        ctx.lineWidth = 2.2;
        ctx.beginPath(); ctx.arc(ux, uy, 14, 0, Math.PI * 2); ctx.stroke();
      }

      const modeTag = u.mode === "nsa"
        ? (u.secondary_cell !== null && u.secondary_cell !== undefined ? "NSA 4G+5G" : "NSA 4G")
        : (u.mode === "lte_only" ? "LTE" : "SA");
      const rsrpTxt = hasSignal && typeof u.rsrp_dbm === "number" ? `${u.rsrp_dbm.toFixed(1)} dBm` : "NO SVC";
      const lbl = `${u.id} [${modeTag}] (${rsrpTxt})`;
      ctx.font = "600 11px Consolas, monospace";
      const tw = ctx.measureText(lbl).width;
      ctx.fillStyle = dark ? "rgba(17,23,32,0.92)" : "rgba(255,255,255,0.94)";
      ctx.fillRect(ux - tw / 2 - 7, uy + 14, tw + 14, 18);
      ctx.strokeStyle = dark ? "#32455D" : "#CBD5E1";
      ctx.strokeRect(ux - tw / 2 - 7, uy + 14, tw + 14, 18);
      ctx.fillStyle = dark ? "#E6EDF5" : "#0F172A";
      ctx.textAlign = "center"; ctx.textBaseline = "middle";
      ctx.fillText(lbl, ux, uy + 23);
      ctx.restore();
    });
  }

  function renderScanReportHtml(scan, ue) {
    if (!scan || !scan.ranked || !scan.ranked.length) {
      return `<div class="scan-report" id="rf-scan-report"><div class="scan-report-title">Quét tần số (RF Scan)</div><div>Chưa có trạm phát nào trên bản đồ.</div></div>`;
    }
    const b = scan.strongest;
    const rows = scan.ranked.map((r) => {
      const isSelected = b && r.cell.id === b.cell.id;
      const isScgActive = ue && ue.mode === "nsa" && ue.secondary_cell === r.cell.pci;
      const cls = isSelected ? "scan-row-best" : (r.status === "ignored" ? "scan-row-ignored" : "");
      const mark = isSelected ? "★ " : (isScgActive ? "+5G " : (r.status === "ignored" ? "× " : ""));
      return `
        <tr class="${cls}">
          <td>${mark}${escapeHtml(r.cell.id.toUpperCase())}</td>
          <td>${escapeHtml(r.cell.band)}</td>
          <td>${r.dist.toFixed(0)}m</td>
          <td>${r.rsrp.toFixed(1)}</td>
        </tr>`;
    }).join("");

    const alertHtml = scan.fallbackReason
      ? `<div class="scan-alert">${escapeHtml(scan.fallbackReason)}</div>`
      : "";

    let stepsHtml = "";
    if (b) {
      if (b.isGnb) {
        const topBeamsTxt = b.ssb.topBeams.map((bm) => `SSB#${bm.idx}(${bm.rsrp.toFixed(1)})`).join(", ");
        stepsHtml = `
          <ol class="scan-steps">
            <li><strong>RF Scan (5G SA):</strong> Chọn <code>${escapeHtml(b.cell.id.toUpperCase())}</code> (${escapeHtml(b.cell.band)}, ${b.cell.fc_ghz} GHz)</li>
            <li><strong>Bắt sóng Beam SSB:</strong> Quét <code>SSB #0..#7</code> (góc ${b.ssb.angleDeg.toFixed(0)}&deg;) &rarr; khóa <code>Best SSB #${b.ssb.bestIdx}</code> [${escapeHtml(topBeamsTxt)}]</li>
            <li><strong>PSS/SSS &rarr; PCI:</strong> <code>N_ID(1)=${b.nid1}</code>, <code>N_ID(2)=${b.nid2}</code> &rarr; <code>PCI = 3×${b.nid1} + ${b.nid2} = ${b.derivedPci}</code></li>
            <li><strong>PBCH MIB &amp; SIB1:</strong> Giải mã bằng <code>PCI=${b.derivedPci}</code> + <code>SSB #${b.ssb.bestIdx}</code>, <code>Srxlev=${b.srxlev.toFixed(1)} dB &gt; 0</code> &rarr; RACH khớp RO của SSB #${b.ssb.bestIdx}</li>
          </ol>`;
      } else {
        const nsaHint = ue && ue.mode === "nsa"
          ? (ue.secondary_cell !== null && ue.secondary_cell !== undefined
              ? `<li><strong>5G SCG Đang bật (EN-DC):</strong> Đã ghép thêm <code>PCI ${ue.secondary_cell}</code> qua <code>SSB #${ue.ssb_beam_idx}</code> (Dual Connectivity 4G+5G).</li>`
              : `<li><strong>5G NSA Ready:</strong> Đã bám 4G Master Anchor. Khi cần thêm tốc độ, bấm <strong>+ Gắn 5G SCG (NSA)</strong> để đo Event B1 &amp; quét Beam SSB trạm 5G.</li>`)
          : `<li><strong>4G LTE RACH:</strong> Chỉ bám eNB (bỏ qua toàn bộ trạm 5G gNB trên bản đồ).</li>`;
        stepsHtml = `
          <ol class="scan-steps">
            <li><strong>RF Scan (4G LTE):</strong> Chọn <code>${escapeHtml(b.cell.id.toUpperCase())}</code> (${escapeHtml(b.cell.band)}, ${b.cell.fc_ghz} GHz, ${b.rsrp.toFixed(1)} dBm)</li>
            <li><strong>LTE PSS/SSS &rarr; PCI:</strong> <code>N_ID(1)=${b.nid1}</code>, <code>N_ID(2)=${b.nid2}</code> &rarr; <code>PCI = 3×${b.nid1} + ${b.nid2} = ${b.derivedPci}</code></li>
            <li><strong>PBCH MIB &amp; SIB1/SIB2:</strong> PLMN <code>452-04</code>, <code>Srxlev=${b.srxlev.toFixed(1)} dB &gt; 0</code>${ue && ue.mode === "nsa" ? " (<code>upperLayerIndication-r15=true</code>)" : ""}</li>
            ${nsaHint}
          </ol>`;
      }
    }

    return `
      <div class="scan-report" id="rf-scan-report">
        <div class="scan-report-title">Quét tần số &amp; Đồng bộ L1 (${escapeHtml(scan.ueId)} · ${escapeHtml(MODE_LABELS[scan.mode || "sa"])})</div>
        ${alertHtml}
        <table class="scan-table">
          <thead><tr><th>Trạm</th><th>Band</th><th>Khoảng cách</th><th>RSRP (dBm)</th></tr></thead>
          <tbody>${rows}</tbody>
        </table>
        ${stepsHtml}
      </div>`;
  }

  function updateEntityPanel() {
    const box = document.getElementById("entity-details");
    if (!box) return;
    if (!selectedEntity && ues.length) selectedEntity = { type: "ue", id: ues[0].id };
    if (!selectedEntity && cells.length) selectedEntity = { type: "cell", id: cells[0].id };
    if (!selectedEntity) {
      box.innerHTML = `<p class="placeholder-text">Chưa có nút nào trên bản đồ. Bấm <strong>+ Thêm trạm</strong> hoặc <strong>+ Thêm UE</strong> để tạo mới.</p>`;
      return;
    }

    const noticeHtml = noticeMessage ? `<div class="scan-alert">${escapeHtml(noticeMessage)}</div>` : "";

    if (selectedEntity.type === "cell") {
      const c = cells.find((x) => x.id === selectedEntity.id);
      if (!c) return;
      const nid1 = Math.floor(c.pci / 3);
      const nid2 = c.pci % 3;
      const isGnb = (c.cell_type || "gnb") === "gnb";
      box.innerHTML = `
        ${noticeHtml}
        <div class="entity-card">
          <h4>Trạm phát: ${escapeHtml(c.id.toUpperCase())}</h4>
          <div class="entity-prop"><span class="prop-name">Loại trạm</span><span class="prop-val">${isGnb ? "5G gNB (8 SSB Beams)" : "4G eNB (LTE CRS)"}</span></div>
          <div class="entity-prop"><span class="prop-name">PCI (PSS/SSS)</span><span class="prop-val">${c.pci} (3×${nid1} + ${nid2})</span></div>
          <div class="entity-prop"><span class="prop-name">Băng tần Viettel</span><span class="prop-val">${escapeHtml(c.band)} (${c.fc_ghz} GHz)</span></div>
          <div class="entity-prop"><span class="prop-name">Tọa độ</span><span class="prop-val">(${c.pos[0]}, ${c.pos[1]}) m</span></div>
          <div class="entity-prop"><span class="prop-name">Công suất Ptx</span><span class="prop-val">${c.tx_power_dbm} dBm</span></div>
          <div class="entity-prop"><span class="prop-name">Tổng trạm / UE</span><span class="prop-val">${cells.length} trạm · ${ues.length} UE</span></div>
        </div>`;
    } else {
      const u = ues.find((x) => x.id === selectedEntity.id);
      if (!u) return;
      const servingCellObj = cells.find((c) => c.pci === u.serving_cell);
      const scgCellObj = (u.secondary_cell !== null && u.secondary_cell !== undefined)
        ? cells.find((c) => c.pci === u.secondary_cell)
        : null;
      const scanHtml = scanReportsByUe[u.id] ? renderScanReportHtml(scanReportsByUe[u.id], u) : "";
      const scgRow = (u.mode === "nsa")
        ? `<div class="entity-prop"><span class="prop-name">5G SCG (NSA)</span><span class="prop-val">${scgCellObj ? `${escapeHtml(scgCellObj.id.toUpperCase())} · PCI ${scgCellObj.pci} (${escapeHtml(scgCellObj.band)})` : "Chưa gắn (chỉ chạy 4G MN)"}</span></div>`
        : "";
      const ssbRow = (u.ssb_beam_idx !== null && u.ssb_beam_idx !== undefined)
        ? `<div class="entity-prop"><span class="prop-name">5G SSB Beam</span><span class="prop-val">SSB #${u.ssb_beam_idx} (trong 8 chùm tia)</span></div>`
        : "";

      box.innerHTML = `
        ${noticeHtml}
        <div class="entity-card">
          <h4>Thuê bao: ${escapeHtml(u.id)}</h4>
          <div class="entity-prop"><span class="prop-name">Chế độ mạng</span><span class="prop-val">${escapeHtml(MODE_LABELS[u.mode || "sa"])}</span></div>
          <div class="entity-prop"><span class="prop-name">SUPI</span><span class="prop-val">${escapeHtml(u.supi)}</span></div>
          <div class="entity-prop"><span class="prop-name">Tọa độ (X, Y)</span><span class="prop-val">(${u.pos[0]}, ${u.pos[1]}) m</span></div>
          <div class="entity-prop"><span class="prop-name">RSRP đo trực tiếp</span><span class="prop-val">${u.serving_cell !== null && typeof u.rsrp_dbm === "number" ? `${u.rsrp_dbm.toFixed(1)} dBm` : "Không có sóng"}</span></div>
          <div class="entity-prop"><span class="prop-name">${u.mode === "nsa" ? "Master 4G Anchor" : "Serving Cell"}</span><span class="prop-val">${servingCellObj ? `${escapeHtml(servingCellObj.id.toUpperCase())} · PCI ${servingCellObj.pci} (${escapeHtml(servingCellObj.band)})` : "-"}</span></div>
          ${scgRow}
          ${ssbRow}
          <div class="entity-prop"><span class="prop-name">RRC</span><span class="prop-val">${escapeHtml(u.state)}</span></div>
          <div class="entity-prop"><span class="prop-name">MM State</span><span class="prop-val">${escapeHtml(u.fgmm_state)}</span></div>
          <div class="entity-prop"><span class="prop-name">Tổng trạm / UE</span><span class="prop-val">${cells.length} trạm · ${ues.length} UE</span></div>
        </div>
        ${scanHtml}`;
    }
  }

  function updateClockBadge() {
    const b = document.getElementById("clock-status-badge");
    if (b) b.textContent = `Bản tin: ${releasedCount} / ${allEvents.length}`;
  }

  function getReleasedEvents() {
    return allEvents.slice(0, releasedCount);
  }

  function ifaceColor(iface) {
    const s = (iface || "").toLowerCase();
    const dark = isDark();
    if (s.startsWith("uu")) return dark ? "#C084FC" : "#7E22CE";
    if (s.startsWith("n2") || s.startsWith("s1-mme") || s.startsWith("xn") || s.startsWith("x2") || s.startsWith("s6a")) return dark ? "#38BDF8" : "#0369A1";
    if (s.startsWith("sbi")) return dark ? "#34D399" : "#047857";
    return dark ? "#FB923C" : "#C2410C";
  }

  function inspectEvent(ev) {
    if (!ev) return;
    const set = (id, val) => { const el = document.getElementById(id); if (el) el.textContent = val; };
    set("msg-name", ev.name);
    set("msg-iface", ev.interface);
    set("msg-proto", ev.protocol);
    set("msg-explanation", `${ev.explanation} (${ev.clause || "3GPP"})`);
    set("msg-decode-tree", JSON.stringify(ev.decode_tree || {}, null, 2));
    set("msg-raw-hex", formatHexDump(ev.raw_hex));

    set("proc-decode-tree-view", JSON.stringify(ev.decode_tree || {}, null, 2));
    set("proc-explanation-view", `${ev.explanation}\n\nTham chiếu chuẩn: ${ev.clause || "3GPP Rel-16"}`);
    set("proc-hex-dump-view", formatHexDump(ev.raw_hex));
  }

  function renderProcedures() {
    const scn = SCENARIOS[activeScenarioId];
    const rel = getReleasedEvents();
    const badge = document.getElementById("proc-count-badge");
    if (badge) badge.textContent = "1";
    const list = document.getElementById("procedure-list");
    if (list && scn) {
      list.innerHTML = `
        <div class="proc-card active">
          <div class="proc-card-title">${escapeHtml(scn.title)}</div>
          <div class="proc-card-meta">
            <span>${rel.length}/${allEvents.length} bản tin</span>
            <span class="proc-status-badge proc-status-success">${rel.length === allEvents.length ? "Hoàn tất" : "Đang phát"}</span>
          </div>
        </div>`;
    }
    const title = document.getElementById("current-proc-title");
    if (title && scn) title.textContent = `${scn.title} (${scn.pcap})`;

    const tl = document.getElementById("proc-messages-timeline");
    if (!tl) return;
    tl.innerHTML = "";
    rel.forEach((ev, idx) => {
      const div = document.createElement("div");
      div.className = "proc-msg-item" + (idx === rel.length - 1 ? " active" : "");
      div.innerHTML = `<span><b>${idx + 1}.</b> ${escapeHtml(ev.name)}</span><span class="badge" style="color:${ifaceColor(ev.interface)}">${escapeHtml(ev.interface)}</span>`;
      div.addEventListener("click", () => {
        tl.querySelectorAll(".proc-msg-item").forEach((el) => el.classList.remove("active"));
        div.classList.add("active");
        inspectEvent(ev);
      });
      tl.appendChild(div);
    });
    if (rel.length) inspectEvent(rel[rel.length - 1]);
  }

  function renderSequenceDiagram() {
    const svg = document.getElementById("sequence-svg");
    if (!svg) return;
    while (svg.firstChild) svg.removeChild(svg.firstChild);

    const rel = getReleasedEvents();
    const entities = [];
    rel.forEach((ev) => {
      if (ev.src && !entities.includes(ev.src)) entities.push(ev.src);
      if (ev.dst && !entities.includes(ev.dst)) entities.push(ev.dst);
    });
    if (!entities.length) entities.push("Air", "UE", "gNB", "AMF", "SMF", "UPF");

    const dark = isDark();
    const width = Math.max(920, entities.length * 165);
    const rowH = 48;
    const headH = 74;
    const totalH = Math.max(520, headH + rel.length * rowH + 40);
    svg.setAttribute("width", width);
    svg.setAttribute("height", totalH);
    svg.setAttribute("viewBox", `0 0 ${width} ${totalH}`);

    const colW = width / (entities.length + 1);
    const xMap = {};
    entities.forEach((e, i) => { xMap[e] = Math.round((i + 1) * colW); });

    const defs = document.createElementNS(SVG_NS, "defs");
    ["uu", "n2", "sbi", "gtp"].forEach((k) => {
      const m = document.createElementNS(SVG_NS, "marker");
      m.setAttribute("id", `m-${k}`);
      m.setAttribute("viewBox", "0 0 10 10");
      m.setAttribute("refX", "8"); m.setAttribute("refY", "5");
      m.setAttribute("markerWidth", "6"); m.setAttribute("markerHeight", "6");
      m.setAttribute("orient", "auto-start-reverse");
      const path = document.createElementNS(SVG_NS, "path");
      path.setAttribute("d", "M 0 1 L 10 5 L 0 9 z");
      path.setAttribute("fill", ifaceColor(k === "gtp" ? "n3" : k));
      m.appendChild(path); defs.appendChild(m);
    });
    svg.appendChild(defs);

    entities.forEach((ent) => {
      const x = xMap[ent];
      const box = document.createElementNS(SVG_NS, "rect");
      box.setAttribute("x", x - 44); box.setAttribute("y", 14);
      box.setAttribute("width", 88); box.setAttribute("height", 28); box.setAttribute("rx", 4);
      box.setAttribute("fill", dark ? "#17202C" : "#FFFFFF");
      box.setAttribute("stroke", dark ? "#32455D" : "#CBD5E1");
      svg.appendChild(box);

      const t = document.createElementNS(SVG_NS, "text");
      t.setAttribute("x", x); t.setAttribute("y", 32);
      t.setAttribute("text-anchor", "middle");
      t.setAttribute("font-size", "12.5"); t.setAttribute("font-weight", "600");
      t.setAttribute("font-family", "Consolas, monospace");
      t.setAttribute("fill", dark ? "#E6EDF5" : "#0F172A");
      t.textContent = ent;
      svg.appendChild(t);

      const l = document.createElementNS(SVG_NS, "line");
      l.setAttribute("x1", x); l.setAttribute("y1", 44);
      l.setAttribute("x2", x); l.setAttribute("y2", totalH - 18);
      l.setAttribute("stroke", dark ? "#2D4057" : "#CBD5E1");
      l.setAttribute("stroke-dasharray", "4,4");
      svg.appendChild(l);
    });

    rel.forEach((ev, idx) => {
      const y = headH + idx * rowH;
      const x1 = xMap[ev.src] || 80;
      const x2 = xMap[ev.dst] || 220;
      const col = ifaceColor(ev.interface);
      const s = (ev.interface || "").toLowerCase();
      const mk = s.startsWith("uu") ? "uu" : (s.startsWith("sbi") ? "sbi" : (s.startsWith("n2") || s.startsWith("s1-mme") || s.startsWith("x") || s.startsWith("s6") ? "n2" : "gtp"));

      const g = document.createElementNS(SVG_NS, "g");
      g.style.cursor = "pointer";
      g.addEventListener("click", () => inspectEvent(ev));

      const line = document.createElementNS(SVG_NS, "line");
      line.setAttribute("x1", x1); line.setAttribute("y1", y);
      line.setAttribute("x2", x2); line.setAttribute("y2", y);
      line.setAttribute("stroke", col); line.setAttribute("stroke-width", "1.8");
      line.setAttribute("marker-end", `url(#m-${mk})`);
      g.appendChild(line);

      const lbl = document.createElementNS(SVG_NS, "text");
      lbl.setAttribute("x", (x1 + x2) / 2); lbl.setAttribute("y", y - 7);
      lbl.setAttribute("text-anchor", "middle");
      lbl.setAttribute("font-size", "11.5"); lbl.setAttribute("font-weight", "600");
      lbl.setAttribute("font-family", "Consolas, monospace");
      lbl.setAttribute("fill", col);
      lbl.textContent = `${ev.seq}. ${ev.name}`;
      g.appendChild(lbl);
      svg.appendChild(g);
    });
  }

  function loadScenario(id) {
    const scn = SCENARIOS[id] || SCENARIOS.power_on;
    if (!scn) return;
    if (autoTimer) { clearInterval(autoTimer); autoTimer = null; }
    activeScenarioId = scn.id;
    cells = JSON.parse(JSON.stringify(scn.cells || []));
    ues = JSON.parse(JSON.stringify(scn.ues || [])).map((u) => ({
      mode: u.mode || "sa",
      secondary_cell: u.secondary_cell !== undefined ? u.secondary_cell : null,
      ssb_beam_idx: u.ssb_beam_idx !== undefined ? u.ssb_beam_idx : null,
      ...u
    }));
    mdtLogs = JSON.parse(JSON.stringify(scn.mdtLogs || []));
    allEvents = JSON.parse(JSON.stringify(scn.events || []));
    scanReportsByUe = {};
    noticeMessage = "";
    releasedCount = allEvents.length;
    activeUeId = ues.length ? ues[0].id : null;
    selectedEntity = activeUeId ? { type: "ue", id: activeUeId } : null;

    recomputeRfForUes(true);
    if (ues.length) {
      scanReportsByUe[ues[0].id] = computeRfScanForUe(ues[0]);
    }
    refreshUeDropdown();

    const meta = document.getElementById("seq-meta-label");
    if (meta) meta.textContent = `${scn.pcap} · ${scn.frames} frames (0 malformed)`;

    updateClockBadge();
    updateEntityPanel();
    renderMap();
    renderProcedures();
    renderSequenceDiagram();
  }

  function syncUeStateFromCurrentEvent() {
    const ev = allEvents[Math.max(0, releasedCount - 1)];
    if (ev && ues.length) {
      if (ev.ue_rrc) ues[0].state = ev.ue_rrc;
      if (ev.ue_mm) ues[0].fgmm_state = ev.ue_mm;
      updateEntityPanel();
      renderMap();
    }
  }

  function stepOne() {
    if (releasedCount < allEvents.length) {
      releasedCount++;
    } else {
      releasedCount = 1;
    }
    syncUeStateFromCurrentEvent();
    updateClockBadge();
    renderProcedures();
    renderSequenceDiagram();
  }

  // Tabs & Subtabs
  function switchTab(tab) {
    currentTab = tab;
    ["map", "procedures", "sequence"].forEach((t) => {
      document.getElementById(`tab-btn-${t}`)?.classList.toggle("active", t === tab);
      document.getElementById(`tab-content-${t}`)?.classList.toggle("active", t === tab);
    });
    if (tab === "map") resizeCanvas();
    if (tab === "sequence") renderSequenceDiagram();
  }

  ["map", "procedures", "sequence"].forEach((t) => {
    document.getElementById(`tab-btn-${t}`)?.addEventListener("click", () => switchTab(t));
  });

  ["decode", "expl", "hex"].forEach((sub) => {
    document.getElementById(`btn-subtab-${sub}`)?.addEventListener("click", () => {
      ["decode", "expl", "hex"].forEach((k) => {
        document.getElementById(`btn-subtab-${k}`)?.classList.toggle("active", k === sub);
        document.getElementById(`proc-subview-${k}`)?.classList.toggle("active", k === sub);
      });
    });
  });

  // Theme
  try {
    const saved = window.localStorage.getItem("emu5g-theme");
    if (saved === "light" || saved === "dark") document.documentElement.setAttribute("data-theme", saved);
  } catch (e) {}
  document.getElementById("btn-theme-toggle")?.addEventListener("click", () => {
    const next = isDark() ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", next);
    try { window.localStorage.setItem("emu5g-theme", next); } catch (e) {}
    renderMap();
    renderSequenceDiagram();
  });

  // Populate Viettel Band Selector
  const bandSel = document.getElementById("select-cell-band");
  if (bandSel) {
    bandSel.innerHTML = "";
    VIETTEL_BANDS.forEach((b) => {
      const opt = document.createElement("option");
      opt.value = b.id;
      opt.textContent = b.label;
      bandSel.appendChild(opt);
    });
  }

  // Populate Scenario Selector
  const scnSel = document.getElementById("select-scenario");
  if (scnSel) {
    Object.values(SCENARIOS).forEach((s) => {
      const opt = document.createElement("option");
      opt.value = s.id; opt.textContent = s.title;
      scnSel.appendChild(opt);
    });
    scnSel.addEventListener("change", (e) => loadScenario(e.target.value));
  }

  // Topology, UE Mode & RF Scan Controls
  document.getElementById("btn-add-cell")?.addEventListener("click", addViettelCell);
  document.getElementById("btn-add-ue")?.addEventListener("click", addViettelUe);
  document.getElementById("btn-delete-entity")?.addEventListener("click", deleteSelectedEntity);
  document.getElementById("btn-rf-scan")?.addEventListener("click", () => runRfScanForActiveUe(true));
  document.getElementById("btn-nsa-scg")?.addEventListener("click", toggleNsaScg);

  document.getElementById("select-ue-mode")?.addEventListener("change", (e) => {
    const nextMode = e.target.value;
    const ue = ues.find((x) => x.id === activeUeId);
    if (!ue) return;
    ue.mode = nextMode;
    ue.secondary_cell = null;
    ue.ssb_beam_idx = null;
    ue.serving_cell = null;
    noticeMessage = "";
    refreshUeDropdown();
    runRfScanForActiveUe(false);
  });

  document.getElementById("select-active-ue")?.addEventListener("change", (e) => {
    const id = e.target.value;
    if (!id) return;
    activeUeId = id;
    selectedEntity = { type: "ue", id: id };
    noticeMessage = "";
    updateNsaButtonState();
    updateEntityPanel();
    renderMap();
  });

  // Playback Controls
  document.getElementById("btn-step")?.addEventListener("click", stepOne);
  document.getElementById("btn-clock-run")?.addEventListener("click", () => {
    if (autoTimer) clearInterval(autoTimer);
    if (releasedCount >= allEvents.length) releasedCount = 0;
    autoTimer = setInterval(() => {
      if (releasedCount < allEvents.length) stepOne();
      else { clearInterval(autoTimer); autoTimer = null; }
    }, 850);
  });
  document.getElementById("btn-clock-pause")?.addEventListener("click", () => {
    if (autoTimer) { clearInterval(autoTimer); autoTimer = null; }
  });
  document.getElementById("btn-clock-reset")?.addEventListener("click", () => {
    loadScenario(activeScenarioId);
    releasedCount = 1;
    syncUeStateFromCurrentEvent();
    updateClockBadge();
    renderProcedures();
    renderSequenceDiagram();
  });

  document.getElementById("btn-heatmap-toggle")?.addEventListener("click", (e) => {
    showHeatmap = !showHeatmap;
    e.currentTarget.classList.toggle("active", showHeatmap);
    e.currentTarget.querySelector(".btn-label").textContent = `Lớp phủ RSRP: ${showHeatmap ? "Bật" : "Tắt"}`;
    renderMap();
  });

  document.getElementById("btn-mdt-toggle")?.addEventListener("click", (e) => {
    showMdt = !showMdt;
    e.currentTarget.classList.toggle("active", showMdt);
    e.currentTarget.querySelector(".btn-label").textContent = `Lớp MDT RSRP: ${showMdt ? "Bật" : "Tắt"}`;
    renderMap();
  });

  document.getElementById("btn-record-mdt")?.addEventListener("click", () => {
    const u = ues.find((x) => x.id === activeUeId) || ues[0];
    if (!u) return;
    mdtLogs.push({ ue_id: u.id, x: u.pos[0], y: u.pos[1], rsrp: u.rsrp_dbm || -85, pci: u.serving_cell, mdt_type: "logged" });
    renderMap();
  });

  document.getElementById("btn-zoom-in")?.addEventListener("click", () => { scale = Math.min(4, scale * 1.25); renderMap(); });
  document.getElementById("btn-zoom-out")?.addEventListener("click", () => { scale = Math.max(0.2, scale * 0.8); renderMap(); });
  document.getElementById("btn-reset-view")?.addEventListener("click", () => { panX = 0; panY = 0; scale = 1.15; renderMap(); });

  document.getElementById("btn-export-svg")?.addEventListener("click", () => {
    renderSequenceDiagram();
    const svg = document.getElementById("sequence-svg");
    if (!svg) return;
    const blob = new Blob([svg.outerHTML], { type: "image/svg+xml;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `emu5g_${activeScenarioId}_sequence.svg`;
    a.click();
    URL.revokeObjectURL(a.href);
  });

  // Canvas Drag & Zoom & WASD
  if (canvas) {
    canvas.addEventListener("wheel", (e) => {
      e.preventDefault();
      scale = Math.max(0.2, Math.min(4.0, scale * (e.deltaY < 0 ? 1.15 : 0.87)));
      renderMap();
    }, { passive: false });

    canvas.addEventListener("mousedown", (e) => {
      const r = canvas.getBoundingClientRect();
      const sx = e.clientX - r.left, sy = e.clientY - r.top;
      for (const u of ues) {
        const [ux, uy] = worldToScreen(u.pos[0], u.pos[1]);
        if (Math.hypot(sx - ux, sy - uy) <= 16) {
          isDragging = true; dragTarget = { type: "ue", ref: u };
          activeUeId = u.id; selectedEntity = { type: "ue", id: u.id };
          noticeMessage = "";
          syncUeDropdownSelection();
          updateEntityPanel(); renderMap(); return;
        }
      }
      for (const c of cells) {
        const [cx, cy] = worldToScreen(c.pos[0], c.pos[1]);
        if (Math.hypot(sx - cx, sy - cy) <= 18) {
          isDragging = true; dragTarget = { type: "cell", ref: c };
          selectedEntity = { type: "cell", id: c.id };
          noticeMessage = "";
          updateEntityPanel(); renderMap(); return;
        }
      }
      isPanning = true; dragStartScreen = [sx, sy]; dragStartWorld = [panX, panY];
    });

    canvas.addEventListener("mousemove", (e) => {
      const r = canvas.getBoundingClientRect();
      const sx = e.clientX - r.left, sy = e.clientY - r.top;
      const [wx, wy] = screenToWorld(sx, sy);
      const cb = document.getElementById("cursor-coords");
      if (cb) cb.textContent = `Tọa độ: X=${Math.round(wx)} m, Y=${Math.round(wy)} m`;

      if (isDragging && dragTarget) {
        dragTarget.ref.pos = [Math.round(wx), Math.round(wy)];
        recomputeRfForUes(false);
        updateEntityPanel();
        renderMap();
      } else if (isPanning) {
        panX = dragStartWorld[0] - (sx - dragStartScreen[0]) / scale;
        panY = dragStartWorld[1] + (sy - dragStartScreen[1]) / scale;
        renderMap();
      }
    });

    const stopDrag = () => { isDragging = false; isPanning = false; dragTarget = null; };
    canvas.addEventListener("mouseup", stopDrag);
    canvas.addEventListener("mouseleave", stopDrag);
  }

  window.addEventListener("keydown", (e) => {
    if (currentTab !== "map" || !activeUeId) return;
    if (e.target && (e.target.tagName === "SELECT" || e.target.tagName === "INPUT" || e.target.tagName === "TEXTAREA")) return;
    const u = ues.find((x) => x.id === activeUeId);
    if (!u) return;
    let dx = 0, dy = 0;
    if (e.key === "ArrowUp" || e.key === "w" || e.key === "W") dy = 10;
    else if (e.key === "ArrowDown" || e.key === "s" || e.key === "S") dy = -10;
    else if (e.key === "ArrowLeft" || e.key === "a" || e.key === "A") dx = -10;
    else if (e.key === "ArrowRight" || e.key === "d" || e.key === "D") dx = 10;
    else return;
    e.preventDefault();
    u.pos = [u.pos[0] + dx, u.pos[1] + dy];
    recomputeRfForUes(false);
    updateEntityPanel();
    renderMap();
  });

  window.addEventListener("resize", resizeCanvas);

  // Read ?scenario=<id> query param
  const params = new URLSearchParams(window.location.search);
  const initialScn = params.get("scenario");
  const startId = (initialScn && SCENARIOS[initialScn]) ? initialScn : "power_on";
  if (scnSel) scnSel.value = startId;
  resizeCanvas();
  loadScenario(startId);
})();
