/* Emu5G Interactive Static RF Studio (100% Client-Side on GitHub Pages)
   Viettel Vietnam Bands ONLY (5G n41 2.55GHz, n28 700MHz; 4G B3 1.835GHz, B1 2.14GHz, B8 945MHz, B28 773MHz)
   Real TR 38.901 UMa Pathloss/RSRP + Multi-Cell / Multi-UE Creation + Live RF Scan (PSS/SSS -> PCI -> MIB/SIB1)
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
  const SVG_NS = "http://www.w3.org/2000/svg";
  const Q_RXLEVMIN_DBM = -120.0;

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
    const ranked = cells.map((c) => {
      const dist = Math.hypot(ue.pos[0] - c.pos[0], ue.pos[1] - c.pos[1]);
      const rsrp = calcRsrpUma(dist, c.tx_power_dbm || 46.0, c.fc_ghz || 2.55);
      const nid1 = Math.floor(c.pci / 3);
      const nid2 = c.pci % 3;
      return {
        cell: c,
        dist: dist,
        rsrp: rsrp,
        nid1: nid1,
        nid2: nid2,
        derivedPci: 3 * nid1 + nid2,
        srxlev: rsrp - Q_RXLEVMIN_DBM
      };
    });
    ranked.sort((a, b) => b.rsrp - a.rsrp);
    return {
      ueId: ue.id,
      pos: [ue.pos[0], ue.pos[1]],
      ranked: ranked,
      strongest: ranked.length ? ranked[0] : null
    };
  }

  function recomputeRfForUes(silent) {
    ues.forEach((ue) => {
      const scan = computeRfScanForUe(ue);
      const best = scan.strongest;
      if (!best) {
        ue.serving_cell = null;
        ue.rsrp_dbm = -140.0;
        return;
      }
      const prevPci = ue.serving_cell;
      ue.rsrp_dbm = best.rsrp;
      ue.serving_cell = best.cell.pci;
      if (scanReportsByUe[ue.id]) {
        scanReportsByUe[ue.id] = scan;
      }
      if (!silent && prevPci !== null && prevPci !== undefined && prevPci !== best.cell.pci) {
        const nextSeq = allEvents.length + 1;
        allEvents.push({
          seq: nextSeq,
          ts_ms: (allEvents[allEvents.length - 1]?.ts_ms || 0) + 40,
          kind: "msg",
          src: "UE",
          dst: best.cell.id.toUpperCase(),
          interface: "Uu",
          protocol: best.cell.cell_type === "enb" ? "LTE-RRC" : "NR-RRC",
          name: `Event A3 Handover (PCI ${prevPci} -> PCI ${best.cell.pci} · ${best.cell.band})`,
          clause: "TS 38.331 Event A3",
          raw_hex: "08010045" + best.cell.pci.toString(16).padStart(2, "0") + "4c",
          decode_tree: {
            "EventA3": {
              "UE": ue.id,
              "OldPCI": prevPci,
              "NewCell": best.cell.id.toUpperCase(),
              "Band": `${best.cell.band} (${best.cell.fc_ghz} GHz)`,
              "NewPCI": best.cell.pci,
              "PSS_SSS": `3 * ${best.nid1} + ${best.nid2} = ${best.derivedPci}`,
              "MeasuredRSRP_dBm": Number(best.rsrp.toFixed(1)),
              "UEPosition_m": ue.pos
            }
          },
          explanation: `${ue.id} di chuyển tới (${ue.pos[0]}, ${ue.pos[1]}) m, RSRP từ ${best.cell.id.toUpperCase()} (${best.cell.band}, PCI ${best.cell.pci}) đạt ${best.rsrp.toFixed(1)} dBm mạnh hơn cell cũ PCI ${prevPci} nên tự chuyển giao.`
        });
        releasedCount = allEvents.length;
        updateClockBadge();
        renderProcedures();
        if (currentTab === "sequence") renderSequenceDiagram();
      }
    });
  }

  function runRfScanForActiveUe(appendEvent) {
    const ue = ues.find((x) => x.id === activeUeId) || ues[0];
    if (!ue) return;
    const scan = computeRfScanForUe(ue);
    scanReportsByUe[ue.id] = scan;
    selectedEntity = { type: "ue", id: ue.id };
    activeUeId = ue.id;
    syncUeDropdownSelection();

    if (scan.strongest) {
      const b = scan.strongest;
      ue.serving_cell = b.cell.pci;
      ue.rsrp_dbm = b.rsrp;
      ue.state = b.srxlev > 0 ? "CAMPED_NORMALLY (RRC_IDLE)" : "NO_SUITABLE_CELL";

      if (appendEvent) {
        const nextSeq = allEvents.length + 1;
        const isLte = (b.cell.cell_type || "gnb") === "enb";
        allEvents.push({
          seq: nextSeq,
          ts_ms: (allEvents[allEvents.length - 1]?.ts_ms || 0) + 15,
          kind: "msg",
          src: "Air",
          dst: "UE",
          interface: "Uu",
          protocol: isLte ? "LTE-PHY / RRC (RF Scan)" : "NR-PHY / RRC (RF Scan)",
          ue_rrc: ue.state,
          ue_mm: ue.fgmm_state,
          name: `RF Scan (${ue.id}) -> Strongest ${b.cell.id.toUpperCase()} (${b.cell.band}) -> PSS/SSS PCI=${b.derivedPci} -> MIB/SIB1`,
          clause: isLte ? "TS 36.211 §6.11 / TS 36.304" : "TS 38.211 §7.4.2 / TS 38.304",
          raw_hex: "0007c830" + b.nid1.toString(16).padStart(4, "0") + b.nid2.toString(16).padStart(2, "0") + b.derivedPci.toString(16).padStart(4, "0"),
          decode_tree: {
            "Step1_RF_Frequency_Scan": scan.ranked.map((r, idx) => ({
              Rank: idx + 1,
              Cell: r.cell.id.toUpperCase(),
              Band: `${r.cell.band} (${r.cell.fc_ghz} GHz)`,
              Distance_m: Number(r.dist.toFixed(1)),
              RSRP_dBm: Number(r.rsrp.toFixed(1))
            })),
            "Step2_PSS_SSS_Sync": {
              "PSS_N_ID_2": b.nid2,
              "SSS_N_ID_1": b.nid1,
              "Formula": `PCI = 3 * ${b.nid1} + ${b.nid2} = ${b.derivedPci}`
            },
            "Step3_PBCH_MIB": {
              "DescramblingKey": `PCI=${b.derivedPci}`,
              "Status": "Decoded (SFN, SCS / CORESET#0)"
            },
            "Step4_PDSCH_SIB1": {
              "PLMN": "452-04 (Viettel)",
              "q_RxLevMin_dBm": Q_RXLEVMIN_DBM,
              "Srxlev_dB": Number(b.srxlev.toFixed(1)),
              "Camped": b.srxlev > 0
            }
          },
          explanation: `${ue.id} quét ${scan.ranked.length} trạm Viettel tại (${ue.pos[0]}, ${ue.pos[1]}) m -> chọn trạm mạnh nhất ${b.cell.id.toUpperCase()} (${b.cell.band}, RSRP=${b.rsrp.toFixed(1)} dBm) -> giải mã PSS (N_ID2=${b.nid2}) & SSS (N_ID1=${b.nid1}) suy ra PCI=${b.derivedPci} -> giải xáo trộn PBCH đọc MIB rồi đọc SIB1 (Srxlev=${b.srxlev.toFixed(1)} dB > 0).`
        });
        releasedCount = allEvents.length;
        updateClockBadge();
        renderProcedures();
        if (currentTab === "sequence") renderSequenceDiagram();
      }
    }

    updateEntityPanel();
    renderMap();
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
      return;
    }
    ues.forEach((u) => {
      const opt = document.createElement("option");
      opt.value = u.id;
      opt.textContent = `${u.id} (${u.supi})`;
      selUe.appendChild(opt);
    });
    if (activeUeId && ues.some((u) => u.id === activeUeId)) {
      selUe.value = activeUeId;
    } else {
      activeUeId = ues[0].id;
      selUe.value = activeUeId;
    }
  }

  function syncUeDropdownSelection() {
    const selUe = document.getElementById("select-active-ue");
    if (selUe && activeUeId) {
      selUe.value = activeUeId;
    }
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

    // Spread newly added cells cleanly on a readable ring around current viewport center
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
    recomputeRfForUes(true);
    updateEntityPanel();
    renderMap();
  }

  function addViettelUe() {
    let idx = 1;
    while (ues.some((u) => u.id === `ue${idx}`)) idx++;
    const newId = `ue${idx}`;
    const supi = `imsi-45204${String(idx).padStart(10, "0")}`;

    const slot = ues.length;
    const angle = slot * 1.35 + 0.8;
    const radius = 65 + Math.floor(slot / 4) * 55;
    const nx = Math.round(panX + Math.cos(angle) * radius);
    const ny = Math.round(panY + Math.sin(angle) * radius);

    const newUe = {
      id: newId,
      supi: supi,
      pos: [nx, ny],
      state: "RF_FREQ_SCAN",
      fgmm_state: "5GMM-DEREGISTERED",
      serving_cell: null,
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

    // Serving links
    ctx.save();
    ctx.setLineDash([5, 4]);
    ctx.strokeStyle = dark ? "#38BDF8" : "#0369A1";
    ctx.lineWidth = 1.6;
    ues.forEach((u) => {
      const c = cells.find((x) => x.pci === u.serving_cell);
      if (c) {
        const [ux, uy] = worldToScreen(u.pos[0], u.pos[1]);
        const [cx, cy] = worldToScreen(c.pos[0], c.pos[1]);
        ctx.beginPath(); ctx.moveTo(ux, uy); ctx.lineTo(cx, cy); ctx.stroke();
      }
    });
    ctx.restore();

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
      ctx.fillStyle = dark ? "#34D399" : "#059669";
      ctx.beginPath(); ctx.arc(ux, uy, 9.5, 0, Math.PI * 2); ctx.fill();
      ctx.strokeStyle = dark ? "#0B1017" : "#FFFFFF";
      ctx.lineWidth = 2; ctx.stroke();

      if ((selectedEntity && selectedEntity.type === "ue" && selectedEntity.id === u.id) || activeUeId === u.id) {
        ctx.strokeStyle = dark ? "#38BDF8" : "#1D4ED8";
        ctx.lineWidth = 2.2;
        ctx.beginPath(); ctx.arc(ux, uy, 14, 0, Math.PI * 2); ctx.stroke();
      }

      const lbl = `${u.id} (${typeof u.rsrp_dbm === "number" ? u.rsrp_dbm.toFixed(1) : "-"} dBm)`;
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

  function renderScanReportHtml(scan) {
    if (!scan || !scan.ranked || !scan.ranked.length) {
      return `<div class="scan-report"><div class="scan-report-title">Quét tần số (RF Scan)</div><div>Chưa có trạm phát nào trên bản đồ.</div></div>`;
    }
    const b = scan.strongest;
    const rows = scan.ranked.map((r, i) => `
      <tr class="${i === 0 ? "scan-row-best" : ""}">
        <td>${i === 0 ? "★ " : ""}${escapeHtml(r.cell.id.toUpperCase())}</td>
        <td>${escapeHtml(r.cell.band)}</td>
        <td>${r.dist.toFixed(0)}m</td>
        <td>${r.rsrp.toFixed(1)}</td>
      </tr>
    `).join("");

    return `
      <div class="scan-report" id="rf-scan-report">
        <div class="scan-report-title">Kết quả Quét tần số &amp; Đồng bộ L1 (${escapeHtml(scan.ueId)})</div>
        <table class="scan-table">
          <thead><tr><th>Trạm</th><th>Band</th><th>Khoảng cách</th><th>RSRP (dBm)</th></tr></thead>
          <tbody>${rows}</tbody>
        </table>
        <ol class="scan-steps">
          <li><strong>Strongest Cell:</strong> <code>${escapeHtml(b.cell.id.toUpperCase())}</code> (${escapeHtml(b.cell.band)}, ${b.cell.fc_ghz} GHz, ${b.rsrp.toFixed(1)} dBm)</li>
          <li><strong>PSS/SSS &rarr; PCI:</strong> <code>N_ID(1)=${b.nid1}</code>, <code>N_ID(2)=${b.nid2}</code> &rarr; <code>PCI = 3×${b.nid1} + ${b.nid2} = ${b.derivedPci}</code></li>
          <li><strong>PBCH MIB:</strong> Giải xáo trộn bằng <code>PCI=${b.derivedPci}</code> &rarr; đọc SFN &amp; CORESET#0</li>
          <li><strong>SIB1 &amp; S-Criterion:</strong> PLMN <code>452-04</code>, <code>Srxlev = ${b.srxlev.toFixed(1)} dB</code> ${b.srxlev > 0 ? "&gt; 0 (CAMPED)" : "&le; 0 (FAIL)"}</li>
        </ol>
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

    if (selectedEntity.type === "cell") {
      const c = cells.find((x) => x.id === selectedEntity.id);
      if (!c) return;
      const nid1 = Math.floor(c.pci / 3);
      const nid2 = c.pci % 3;
      box.innerHTML = `
        <div class="entity-card">
          <h4>Trạm phát: ${escapeHtml(c.id.toUpperCase())}</h4>
          <div class="entity-prop"><span class="prop-name">Loại trạm</span><span class="prop-val">${escapeHtml((c.cell_type || "gnb").toUpperCase())}</span></div>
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
      const scanHtml = scanReportsByUe[u.id] ? renderScanReportHtml(scanReportsByUe[u.id]) : "";
      box.innerHTML = `
        <div class="entity-card">
          <h4>Thuê bao: ${escapeHtml(u.id)}</h4>
          <div class="entity-prop"><span class="prop-name">SUPI</span><span class="prop-val">${escapeHtml(u.supi)}</span></div>
          <div class="entity-prop"><span class="prop-name">Tọa độ (X, Y)</span><span class="prop-val">(${u.pos[0]}, ${u.pos[1]}) m</span></div>
          <div class="entity-prop"><span class="prop-name">RSRP đo trực tiếp</span><span class="prop-val">${typeof u.rsrp_dbm === "number" ? u.rsrp_dbm.toFixed(1) : "-"} dBm</span></div>
          <div class="entity-prop"><span class="prop-name">Serving Cell</span><span class="prop-val">${servingCellObj ? `${escapeHtml(servingCellObj.id.toUpperCase())} · PCI ${servingCellObj.pci} (${escapeHtml(servingCellObj.band)})` : (u.serving_cell !== null ? `PCI ${u.serving_cell}` : "-")}</span></div>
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
    ues = JSON.parse(JSON.stringify(scn.ues || []));
    mdtLogs = JSON.parse(JSON.stringify(scn.mdtLogs || []));
    allEvents = JSON.parse(JSON.stringify(scn.events || []));
    scanReportsByUe = {};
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

  // Topology & RF Scan Controls
  document.getElementById("btn-add-cell")?.addEventListener("click", addViettelCell);
  document.getElementById("btn-add-ue")?.addEventListener("click", addViettelUe);
  document.getElementById("btn-delete-entity")?.addEventListener("click", deleteSelectedEntity);
  document.getElementById("btn-rf-scan")?.addEventListener("click", () => runRfScanForActiveUe(true));

  document.getElementById("select-active-ue")?.addEventListener("change", (e) => {
    const id = e.target.value;
    if (!id) return;
    activeUeId = id;
    selectedEntity = { type: "ue", id: id };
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
          syncUeDropdownSelection();
          updateEntityPanel(); renderMap(); return;
        }
      }
      for (const c of cells) {
        const [cx, cy] = worldToScreen(c.pos[0], c.pos[1]);
        if (Math.hypot(sx - cx, sy - cy) <= 18) {
          isDragging = true; dragTarget = { type: "cell", ref: c };
          selectedEntity = { type: "cell", id: c.id };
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
