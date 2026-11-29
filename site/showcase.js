/* Emu5G Scroll-Craft Showcase Controller (Live Surface + Scroll-as-Playhead Trace Rail) */
(function () {
  const SCENARIOS = window.EMU5G_SCENARIOS || {};
  const PROOFS = window.EMU5G_PCAP_PROOFS || [];
  const SVG_NS = "http://www.w3.org/2000/svg";

  function isDark() {
    return (document.documentElement.getAttribute("data-theme") || "dark") !== "light";
  }

  function ifaceColor(iface) {
    const s = (iface || "").toLowerCase();
    const dark = isDark();
    if (s.startsWith("uu")) return dark ? "#C084FC" : "#7E22CE";
    if (s.startsWith("n2") || s.startsWith("s1-mme") || s.startsWith("xn") || s.startsWith("x2") || s.startsWith("s6a")) return dark ? "#38BDF8" : "#0369A1";
    if (s.startsWith("sbi")) return dark ? "#34D399" : "#047857";
    return dark ? "#FB923C" : "#C2410C";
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
      const hexPart = bytes.join(" ").padEnd(47, " ");
      lines.push(`${(off / 2).toString(16).padStart(4, "0")}  ${hexPart}  |${ascii}|`);
    }
    return lines.join("\n");
  }

  // -------------------------------------------------------------------------
  // 1. THEME TOGGLE
  // -------------------------------------------------------------------------
  try {
    const saved = window.localStorage.getItem("emu5g-theme");
    if (saved === "light" || saved === "dark") {
      document.documentElement.setAttribute("data-theme", saved);
    }
  } catch (e) {}

  const themeBtn = document.getElementById("showcase-theme-btn");
  if (themeBtn) {
    themeBtn.addEventListener("click", () => {
      const next = isDark() ? "light" : "dark";
      document.documentElement.setAttribute("data-theme", next);
      try { window.localStorage.setItem("emu5g-theme", next); } catch (e) {}
      drawHeroCanvas();
      drawMdtProbe();
      renderVonrStep(currentVonrIdx);
    });
  }

  // -------------------------------------------------------------------------
  // 2. STAGE 1: DIMENSIONAL LIVE RF WORKBENCH CANVAS
  // -------------------------------------------------------------------------
  const heroCanvas = document.getElementById("hero-rf-canvas");
  const heroReadout = document.getElementById("hero-rf-readout");
  let heroMouse = { x: 0.62, y: 0.34, active: false };
  const heroNodes = [
    { id: "gNB#1", sub: "n78 · 3.5 GHz", nx: 0.24, ny: 0.26, kind: "gnb", ptx: 43, fc: 3.5 },
    { id: "gNB#2", sub: "n78 · PCI 2", nx: 0.72, ny: 0.24, kind: "gnb", ptx: 43, fc: 3.5 },
    { id: "eNB#1", sub: "B3 · 1.8 GHz", nx: 0.56, ny: 0.56, kind: "enb", ptx: 46, fc: 1.8 }
  ];

  function calcRsrpUma(distM, ptx, fcGhz) {
    const d3d = Math.max(10, Math.hypot(distM, 23.5));
    const pl = 28.0 + 22.0 * Math.log10(d3d) + 20.0 * Math.log10(fcGhz);
    return ptx - pl - 22.0; // approx per-RE RSRP scale matching TR 38.901 UMa
  }

  function drawHeroCanvas() {
    if (!heroCanvas) return;
    const rect = heroCanvas.getBoundingClientRect();
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const w = Math.max(320, Math.floor(rect.width));
    const h = Math.max(320, Math.floor(rect.height));
    if (heroCanvas.width !== w * dpr || heroCanvas.height !== h * dpr) {
      heroCanvas.width = w * dpr;
      heroCanvas.height = h * dpr;
    }
    const ctx = heroCanvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    const dark = isDark();
    ctx.fillStyle = dark ? "#0B0F14" : "#EEF2F6";
    ctx.fillRect(0, 0, w, h);

    // Subtle parallax offset driven by pointer
    const ox = (heroMouse.x - 0.5) * 18;
    const oy = (heroMouse.y - 0.5) * 14;

    // Draw RF coverage contours around cells
    heroNodes.forEach((n) => {
      const cx = n.nx * w + ox * 0.7;
      const cy = n.ny * h + oy * 0.7;
      const col = n.kind === "gnb" ? (dark ? "#38BDF8" : "#1D4ED8") : (dark ? "#34D399" : "#059669");

      [70, 135, 205].forEach((rad, i) => {
        ctx.save();
        ctx.strokeStyle = col;
        ctx.globalAlpha = (dark ? 0.24 : 0.22) - i * 0.055;
        ctx.lineWidth = 1;
        ctx.setLineDash([4, 6]);
        ctx.beginPath();
        ctx.arc(cx, cy, rad, 0, Math.PI * 2);
        ctx.stroke();
        ctx.restore();
      });

      // Tower vector glyph
      ctx.save();
      ctx.fillStyle = col;
      ctx.beginPath();
      ctx.arc(cx, cy, 11, 0, Math.PI * 2);
      ctx.fill();
      ctx.strokeStyle = dark ? "#06131E" : "#FFFFFF";
      ctx.lineWidth = 1.6;
      ctx.beginPath();
      ctx.moveTo(cx, cy - 4);
      ctx.lineTo(cx, cy + 4);
      ctx.moveTo(cx - 3.5, cy + 4);
      ctx.lineTo(cx + 3.5, cy + 4);
      ctx.moveTo(cx - 3.5, cy - 2);
      ctx.lineTo(cx, cy - 4.5);
      ctx.lineTo(cx + 3.5, cy - 2);
      ctx.stroke();

      ctx.font = "600 11px Consolas, monospace";
      ctx.fillStyle = dark ? "#E6EDF5" : "#0F172A";
      ctx.fillText(`${n.id} (${n.sub})`, cx + 16, cy + 4);
      ctx.restore();
    });

    // Interactive UE Probe Cursor
    const ux = heroMouse.x * w;
    const uy = heroMouse.y * h;
    let bestNode = heroNodes[0];
    let bestRsrp = -200;
    heroNodes.forEach((n) => {
      const cx = n.nx * w + ox * 0.7;
      const cy = n.ny * h + oy * 0.7;
      const distM = Math.hypot(ux - cx, uy - cy) * 1.1;
      const rsrp = calcRsrpUma(distM, n.ptx, n.fc);
      if (rsrp > bestRsrp) {
        bestRsrp = rsrp;
        bestNode = { ...n, cx, cy, distM };
      }
    });

    // Serving link line
    ctx.save();
    ctx.strokeStyle = dark ? "#38BDF8" : "#1D4ED8";
    ctx.lineWidth = 1.5;
    ctx.setLineDash([5, 4]);
    ctx.beginPath();
    ctx.moveTo(ux, uy);
    ctx.lineTo(bestNode.cx, bestNode.cy);
    ctx.stroke();
    ctx.restore();

    // UE dot
    ctx.save();
    ctx.fillStyle = dark ? "#34D399" : "#059669";
    ctx.beginPath();
    ctx.arc(ux, uy, 7, 0, Math.PI * 2);
    ctx.fill();
    ctx.strokeStyle = dark ? "#0B0F14" : "#FFFFFF";
    ctx.lineWidth = 2;
    ctx.stroke();
    ctx.font = "600 11px Consolas, monospace";
    ctx.fillStyle = dark ? "#E6EDF5" : "#0F172A";
    ctx.fillText(`UE · ${bestRsrp.toFixed(1)} dBm`, ux + 12, uy - 8);
    ctx.restore();

    if (heroReadout) {
      heroReadout.textContent = `Serving: ${bestNode.id} · d=${Math.round(bestNode.distM)} m · RSRP=${bestRsrp.toFixed(1)} dBm`;
    }
  }

  if (heroCanvas) {
    const heroSection = document.getElementById("stage-workbench");
    heroSection.addEventListener("mousemove", (e) => {
      const rect = heroCanvas.getBoundingClientRect();
      heroMouse.x = Math.max(0.05, Math.min(0.95, (e.clientX - rect.left) / rect.width));
      heroMouse.y = Math.max(0.08, Math.min(0.92, (e.clientY - rect.top) / rect.height));
      heroMouse.active = true;
      drawHeroCanvas();
    });
    window.addEventListener("resize", () => {
      drawHeroCanvas();
      drawMdtProbe();
    });
    drawHeroCanvas();
  }

  // -------------------------------------------------------------------------
  // 3. STAGE 2: 5G SA & VONR TOPOLOGY STEPPER
  // -------------------------------------------------------------------------
  const vonrEvents = (SCENARIOS.vonr && SCENARIOS.vonr.events) || [];
  const vonrNodes = [
    { id: "UE", x: 65, y: 105, ip: "10.45.0.2" },
    { id: "gNB", x: 195, y: 105, ip: "127.0.0.2" },
    { id: "AMF", x: 345, y: 55, ip: "127.0.0.5" },
    { id: "AUSF", x: 495, y: 55, ip: "127.0.0.8" },
    { id: "SMF", x: 520, y: 155, ip: "127.0.0.4" },
    { id: "UPF", x: 685, y: 155, ip: "127.0.0.7" },
    { id: "P-CSCF", x: 845, y: 105, ip: "127.0.0.26" }
  ];
  const vonrLinks = [
    ["UE", "gNB", "Uu"],
    ["gNB", "AMF", "N2"],
    ["AMF", "AUSF", "Nausf"],
    ["AMF", "SMF", "N11"],
    ["SMF", "UPF", "N4"],
    ["gNB", "UPF", "N3"],
    ["UPF", "P-CSCF", "N6"]
  ];

  let currentVonrIdx = 0;

  function renderVonrStep(idx) {
    if (!vonrEvents.length) return;
    currentVonrIdx = Math.max(0, Math.min(vonrEvents.length - 1, idx));
    const ev = vonrEvents[currentVonrIdx];
    const dark = isDark();

    const counter = document.getElementById("vonr-step-counter");
    const ifacePill = document.getElementById("vonr-iface-pill");
    const nameEl = document.getElementById("vonr-pkt-name");
    const clauseEl = document.getElementById("vonr-pkt-clause");
    const explEl = document.getElementById("vonr-pkt-expl");
    const protoEl = document.getElementById("vonr-pkt-proto");
    const decEl = document.getElementById("vonr-decode-pre");
    const hexEl = document.getElementById("vonr-hex-pre");

    if (counter) counter.textContent = `FRAME ${currentVonrIdx + 1} / ${vonrEvents.length}`;
    if (ifacePill) ifacePill.textContent = `${ev.interface} · ${ev.protocol}`;
    if (nameEl) nameEl.textContent = `${ev.src} -> ${ev.dst} : ${ev.name}`;
    if (clauseEl) clauseEl.textContent = ev.clause || "3GPP Rel-16";
    if (explEl) explEl.textContent = ev.explanation;
    if (protoEl) protoEl.textContent = ev.protocol;
    if (decEl) decEl.textContent = JSON.stringify(ev.decode_tree, null, 2);
    if (hexEl) hexEl.textContent = formatHexDump(ev.raw_hex);

    const svg = document.getElementById("vonr-topo-svg");
    if (!svg) return;
    while (svg.firstChild) svg.removeChild(svg.firstChild);

    const nodeById = Object.fromEntries(vonrNodes.map((n) => [n.id, n]));
    const activeCol = ifaceColor(ev.interface);

    // Links
    vonrLinks.forEach(([a, b, lbl]) => {
      const na = nodeById[a], nb = nodeById[b];
      const isActive = (ev.src === a && ev.dst === b) || (ev.src === b && ev.dst === a) ||
        (ev.interface === "N3" && (lbl === "N3" || lbl === "N6" || lbl === "Uu"));
      const line = document.createElementNS(SVG_NS, "line");
      line.setAttribute("x1", na.x); line.setAttribute("y1", na.y);
      line.setAttribute("x2", nb.x); line.setAttribute("y2", nb.y);
      line.setAttribute("stroke", isActive ? activeCol : (dark ? "#28384D" : "#CBD5E1"));
      line.setAttribute("stroke-width", isActive ? "2.6" : "1.2");
      if (isActive) line.setAttribute("stroke-dasharray", "6,3");
      svg.appendChild(line);

      const t = document.createElementNS(SVG_NS, "text");
      t.setAttribute("x", (na.x + nb.x) / 2);
      t.setAttribute("y", (na.y + nb.y) / 2 - 6);
      t.setAttribute("text-anchor", "middle");
      t.setAttribute("font-size", "10");
      t.setAttribute("font-family", "Consolas, monospace");
      t.setAttribute("fill", isActive ? activeCol : (dark ? "#6F839B" : "#64748B"));
      t.textContent = lbl;
      svg.appendChild(t);
    });

    // Nodes
    vonrNodes.forEach((n) => {
      const lit = ev.src === n.id || ev.dst === n.id;
      const g = document.createElementNS(SVG_NS, "g");
      const rect = document.createElementNS(SVG_NS, "rect");
      rect.setAttribute("x", n.x - 42);
      rect.setAttribute("y", n.y - 22);
      rect.setAttribute("width", "84");
      rect.setAttribute("height", "44");
      rect.setAttribute("rx", "6");
      rect.setAttribute("fill", lit ? (dark ? "#17273A" : "#EFF6FF") : (dark ? "#111720" : "#FFFFFF"));
      rect.setAttribute("stroke", lit ? activeCol : (dark ? "#32455D" : "#CBD5E1"));
      rect.setAttribute("stroke-width", lit ? "2" : "1");
      g.appendChild(rect);

      const title = document.createElementNS(SVG_NS, "text");
      title.setAttribute("x", n.x);
      title.setAttribute("y", n.y - 2);
      title.setAttribute("text-anchor", "middle");
      title.setAttribute("font-size", "12");
      title.setAttribute("font-weight", "700");
      title.setAttribute("font-family", "Consolas, monospace");
      title.setAttribute("fill", dark ? "#E6EDF5" : "#0F172A");
      title.textContent = n.id;
      g.appendChild(title);

      const ip = document.createElementNS(SVG_NS, "text");
      ip.setAttribute("x", n.x);
      ip.setAttribute("y", n.y + 13);
      ip.setAttribute("text-anchor", "middle");
      ip.setAttribute("font-size", "9.5");
      ip.setAttribute("font-family", "Consolas, monospace");
      ip.setAttribute("fill", dark ? "#788CA4" : "#52657A");
      ip.textContent = n.ip;
      g.appendChild(ip);
      svg.appendChild(g);
    });
  }
  renderVonrStep(0);

  // -------------------------------------------------------------------------
  // 4. STAGE 3 (THE PEAK): EPS FALLBACK N26 & EN-DC OPTION 3X
  // -------------------------------------------------------------------------
  let peakMode = "eps_fallback";
  let peakIdx = 0;

  function renderPeak(idx) {
    const scn = SCENARIOS[peakMode];
    if (!scn) return;
    const evs = scn.events || [];
    peakIdx = Math.max(0, Math.min(evs.length - 1, idx));
    const ev = evs[peakIdx];

    const listEl = document.getElementById("peak-event-list");
    if (listEl) {
      listEl.innerHTML = "";
      evs.forEach((item, i) => {
        const b = document.createElement("button");
        b.type = "button";
        b.className = "peak-ev-row" + (i === peakIdx ? " active" : "");
        b.innerHTML = `<span>${i + 1}. ${item.name}</span><span>${item.interface}</span>`;
        b.addEventListener("click", () => renderPeak(i));
        listEl.appendChild(b);
      });
    }

    const fill = document.getElementById("peak-progress-fill");
    if (fill) fill.style.width = `${Math.round(((peakIdx + 1) / evs.length) * 100)}%`;

    const brTag = document.getElementById("bridge-iface-tag");
    const brCrypto = document.getElementById("bridge-crypto-tag");
    const brPulse = document.getElementById("bridge-pulse");
    if (brTag) brTag.textContent = `${ev.interface} · ${ev.protocol}`;
    if (brCrypto) brCrypto.textContent = peakMode === "eps_fallback" ? "K_ASME' FC=0x74 (A.14.2)" : "S-KgNB FC=0x1C (A.15)";
    if (brPulse) brPulse.style.transform = `translateX(${Math.round((peakIdx / Math.max(1, evs.length - 1)) * 120)}%)`;

    // Light matching nodes
    document.querySelectorAll("#rat-nodes-5g li, #rat-nodes-4g li").forEach((li) => {
      const k = li.getAttribute("data-node") || "";
      const hit = (ev.src || "").includes(k) || (ev.dst || "").includes(k) ||
        (k === "eNB" && ((ev.src || "").includes("MeNB") || (ev.dst || "").includes("MeNB"))) ||
        (k === "gNB" && ((ev.src || "").includes("SgNB") || (ev.dst || "").includes("SgNB")));
      li.classList.toggle("lit", hit);
    });

    const tEl = document.getElementById("peak-detail-title");
    const cEl = document.getElementById("peak-detail-clause");
    const eEl = document.getElementById("peak-detail-expl");
    const trEl = document.getElementById("peak-detail-tree");
    if (tEl) tEl.textContent = `${ev.src} -> ${ev.dst} : ${ev.name}`;
    if (cEl) cEl.textContent = ev.clause;
    if (eEl) eEl.textContent = ev.explanation;
    if (trEl) trEl.textContent = JSON.stringify(ev.decode_tree, null, 2);
  }

  document.querySelectorAll(".mode-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      peakMode = btn.getAttribute("data-peak-mode") || "eps_fallback";
      document.querySelectorAll(".mode-btn").forEach((b) => {
        const active = b === btn;
        b.classList.toggle("active", active);
        b.setAttribute("aria-selected", active ? "true" : "false");
      });
      renderPeak(0);
    });
  });
  renderPeak(0);

  // -------------------------------------------------------------------------
  // 5. STAGE 4: RF / MDT PROBE CANVAS + 8-PCAP VERBATIM TABLE
  // -------------------------------------------------------------------------
  const mdtCanvas = document.getElementById("mdt-probe-canvas");
  const probeReadout = document.getElementById("probe-rsrp-readout");
  let probeCursor = { x: 250, y: 155 };

  function drawMdtProbe() {
    if (!mdtCanvas) return;
    const ctx = mdtCanvas.getContext("2d");
    const w = mdtCanvas.width;
    const h = mdtCanvas.height;
    const dark = isDark();

    ctx.fillStyle = dark ? "#0B1017" : "#F8FAFC";
    ctx.fillRect(0, 0, w, h);

    const gnb = { x: 110, y: 160 };
    // Heatmap grid cells
    const cellSz = 16;
    for (let y = 0; y < h; y += cellSz) {
      for (let x = 0; x < w; x += cellSz) {
        const dM = Math.hypot(x - gnb.x, y - gnb.y) * 1.05;
        const rsrp = calcRsrpUma(dM, 46, 3.5);
        let col = "rgba(239,68,68,0.16)";
        if (rsrp >= -80) col = "rgba(34,197,94,0.20)";
        else if (rsrp >= -95) col = "rgba(234,179,8,0.18)";
        else if (rsrp >= -110) col = "rgba(249,115,22,0.17)";
        ctx.fillStyle = col;
        ctx.fillRect(x, y, cellSz - 1, cellSz - 1);
      }
    }

    // Logged MDT points from real T10.2 scenario
    const pts = [
      { x: 165, y: 150, rsrp: -75, tag: "I" },
      { x: 235, y: 138, rsrp: -86, tag: "L" },
      { x: 310, y: 128, rsrp: -97, tag: "L" },
      { x: 388, y: 120, rsrp: -104, tag: "L" }
    ];

    // Trajectory
    ctx.strokeStyle = dark ? "#38BDF8" : "#1D4ED8";
    ctx.setLineDash([4, 4]);
    ctx.beginPath();
    pts.forEach((pt, i) => (i === 0 ? ctx.moveTo(pt.x, pt.y) : ctx.lineTo(pt.x, pt.y)));
    ctx.stroke();
    ctx.setLineDash([]);

    pts.forEach((pt) => {
      const col = pt.rsrp >= -80 ? "#22c55e" : pt.rsrp >= -95 ? "#eab308" : "#f97316";
      ctx.fillStyle = col;
      ctx.strokeStyle = dark ? "#0B1017" : "#0F172A";
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      if (pt.tag === "L") {
        ctx.moveTo(pt.x, pt.y - 7); ctx.lineTo(pt.x + 7, pt.y);
        ctx.lineTo(pt.x, pt.y + 7); ctx.lineTo(pt.x - 7, pt.y);
        ctx.closePath();
      } else {
        ctx.arc(pt.x, pt.y, 6, 0, Math.PI * 2);
      }
      ctx.fill();
      ctx.stroke();

      ctx.font = "600 10px Consolas, monospace";
      ctx.fillStyle = dark ? "#E6EDF5" : "#0F172A";
      ctx.fillText(`MDT[${pt.tag}] ${pt.rsrp}dBm`, pt.x - 24, pt.y - 12);
    });

    // gNB
    ctx.fillStyle = dark ? "#38BDF8" : "#1D4ED8";
    ctx.beginPath();
    ctx.arc(gnb.x, gnb.y, 11, 0, Math.PI * 2);
    ctx.fill();
    ctx.font = "600 11px Consolas, monospace";
    ctx.fillStyle = dark ? "#E6EDF5" : "#0F172A";
    ctx.fillText("gNB#1 (PCI 1)", gnb.x - 36, gnb.y + 24);

    // Interactive probe crosshair
    const dM = Math.hypot(probeCursor.x - gnb.x, probeCursor.y - gnb.y) * 1.05;
    const rsrp = calcRsrpUma(dM, 46, 3.5);
    ctx.strokeStyle = dark ? "#E6EDF5" : "#0F172A";
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(probeCursor.x - 8, probeCursor.y); ctx.lineTo(probeCursor.x + 8, probeCursor.y);
    ctx.moveTo(probeCursor.x, probeCursor.y - 8); ctx.lineTo(probeCursor.x, probeCursor.y + 8);
    ctx.stroke();

    if (probeReadout) {
      probeReadout.textContent = `d=${Math.round(dM)}m · RSRP: ${rsrp.toFixed(1)} dBm`;
    }
  }

  if (mdtCanvas) {
    mdtCanvas.addEventListener("mousemove", (e) => {
      const r = mdtCanvas.getBoundingClientRect();
      probeCursor.x = ((e.clientX - r.left) / r.width) * mdtCanvas.width;
      probeCursor.y = ((e.clientY - r.top) / r.height) * mdtCanvas.height;
      drawMdtProbe();
    });
    drawMdtProbe();
  }

  const tbody = document.getElementById("pcap-proof-tbody");
  if (tbody) {
    tbody.innerHTML = "";
    PROOFS.forEach((row) => {
      const tr = document.createElement("tr");
      tr.innerHTML = `
        <td>${row.suite}</td>
        <td>${row.frames}</td>
        <td class="cell-ok">${row.malformed}</td>
        <td class="cell-ok">${row.badCrc}</td>
        <td class="cell-wire">${row.highlight}</td>
      `;
      tbody.appendChild(tr);
    });
  }

  // -------------------------------------------------------------------------
  // 6. STAGE 5: INTERACTIVE SCENARIO LAUNCHER
  // -------------------------------------------------------------------------
  const pickerEl = document.getElementById("scenario-picker");
  const scnList = Object.values(SCENARIOS);
  let selectedScnId = "vonr";

  function selectLauncherScenario(id) {
    const scn = SCENARIOS[id];
    if (!scn) return;
    selectedScnId = id;
    document.querySelectorAll(".scn-pick-btn").forEach((b) => {
      const act = b.getAttribute("data-scn-id") === id;
      b.classList.toggle("active", act);
      b.setAttribute("aria-checked", act ? "true" : "false");
    });

    const t = document.getElementById("launch-scn-title");
    const b = document.getElementById("launch-scn-badge");
    const s = document.getElementById("launch-scn-summary");
    const p = document.getElementById("cmd-pytest");
    const ts = document.getElementById("cmd-tshark");
    const a = document.getElementById("btn-launch-studio");
    if (t) t.textContent = scn.title;
    if (b) b.textContent = scn.badge;
    if (s) s.textContent = scn.summary;
    if (p) p.textContent = scn.testCmd;
    if (ts) ts.textContent = scn.tsharkCmd;
    if (a) a.setAttribute("href", `./studio.html?scenario=${encodeURIComponent(id)}`);
  }

  if (pickerEl) {
    scnList.forEach((scn) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "scn-pick-btn";
      btn.setAttribute("role", "radio");
      btn.setAttribute("data-scn-id", scn.id);
      btn.innerHTML = `
        <span class="scn-pick-title">${scn.title}</span>
        <span class="scn-pick-meta">${scn.pcap} · ${scn.frames} frames</span>
      `;
      btn.addEventListener("click", () => selectLauncherScenario(scn.id));
      pickerEl.appendChild(btn);
    });
    selectLauncherScenario("vonr");
  }

  document.querySelectorAll(".copy-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const targetId = btn.getAttribute("data-copy-target");
      const el = document.getElementById(targetId);
      if (!el || !navigator.clipboard) return;
      navigator.clipboard.writeText(el.textContent || "").then(() => {
        const orig = btn.textContent;
        btn.textContent = "Đã sao chép";
        setTimeout(() => { btn.textContent = orig; }, 1400);
      });
    });
  });

  // -------------------------------------------------------------------------
  // 7. SIGNATURE MOVE: SCROLL-AS-PLAYHEAD 3GPP PROTOCOL TRACE RAIL
  // -------------------------------------------------------------------------
  const railEvents = [
    ...(SCENARIOS.vonr ? SCENARIOS.vonr.events.slice(0, 6) : []),
    ...(SCENARIOS.eps_fallback ? SCENARIOS.eps_fallback.events.slice(1, 6) : []),
    ...(SCENARIOS.endc ? SCENARIOS.endc.events.slice(1, 4) : []),
    ...(SCENARIOS.mdt ? SCENARIOS.mdt.events.slice(3, 6) : [])
  ];

  const railTrack = document.getElementById("rail-track");
  const railPlayhead = document.getElementById("rail-playhead");
  const railMsgLabel = document.getElementById("rail-msg-label");
  const railDot = document.getElementById("rail-iface-dot");
  const railHex = document.getElementById("rail-hex-preview");
  const drawer = document.getElementById("trace-drawer");
  const btnToggleDrawer = document.getElementById("btn-toggle-drawer");
  const btnCloseDrawer = document.getElementById("btn-close-drawer");

  let activeRailIdx = 0;

  function setDrawerOpen(open) {
    if (!drawer || !btnToggleDrawer) return;
    drawer.hidden = !open;
    btnToggleDrawer.setAttribute("aria-expanded", open ? "true" : "false");
  }

  if (btnToggleDrawer) {
    btnToggleDrawer.addEventListener("click", () => setDrawerOpen(drawer.hidden));
  }
  if (btnCloseDrawer) {
    btnCloseDrawer.addEventListener("click", () => setDrawerOpen(false));
  }

  function updateRailSelection(idx, manual) {
    if (!railEvents.length) return;
    activeRailIdx = Math.max(0, Math.min(railEvents.length - 1, idx));
    const ev = railEvents[activeRailIdx];
    const col = ifaceColor(ev.interface);

    if (railMsgLabel) railMsgLabel.textContent = `${ev.src} -> ${ev.dst}: ${ev.name}`;
    if (railDot) railDot.style.backgroundColor = col;
    if (railHex) railHex.textContent = (ev.raw_hex || "").slice(0, 24).replace(/(..)/g, "$1 ").trim();

    const dName = document.getElementById("drawer-msg-name");
    const dClause = document.getElementById("drawer-msg-clause");
    const dExpl = document.getElementById("drawer-msg-expl");
    const dHex = document.getElementById("drawer-msg-hex");
    if (dName) dName.textContent = `${ev.interface} | ${ev.name}`;
    if (dClause) dClause.textContent = ev.clause || ev.protocol;
    if (dExpl) dExpl.textContent = ev.explanation;
    if (dHex) dHex.textContent = formatHexDump(ev.raw_hex);

    if (railTrack) {
      railTrack.querySelectorAll(".rail-stamp").forEach((s, i) => {
        s.classList.toggle("passed", i <= activeRailIdx);
        s.classList.toggle("current", i === activeRailIdx);
      });
    }
    if (manual) setDrawerOpen(true);
  }

  if (railTrack && railEvents.length) {
    railEvents.forEach((ev, idx) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "rail-stamp";
      btn.style.setProperty("--stamp-color", ifaceColor(ev.interface));
      btn.title = `${idx + 1}. [${ev.interface}] ${ev.name}`;
      btn.setAttribute("aria-label", `${ev.name} (${ev.interface})`);
      btn.addEventListener("click", () => updateRailSelection(idx, true));
      railTrack.appendChild(btn);
    });
    updateRailSelection(0, false);
  }

  // Sync scroll progress to: (a) Top Stage Nav, (b) Stage 2 VoNR step, (c) Stage 3 Peak step, (d) Bottom Trace Rail Playhead
  const vonrSection = document.getElementById("stage-vonr");
  const peakSection = document.getElementById("stage-interrat");
  const stageSections = Array.from(document.querySelectorAll("[data-stage-section]"));
  const navLinks = Array.from(document.querySelectorAll(".stage-link"));

  function readScrollProgress(el) {
    if (!el) return 0;
    const rect = el.getBoundingClientRect();
    const total = Math.max(1, el.offsetHeight - window.innerHeight);
    return Math.max(0, Math.min(1, -rect.top / total));
  }

  function onScrollSync() {
    const docMax = Math.max(1, document.documentElement.scrollHeight - window.innerHeight);
    const globalP = Math.max(0, Math.min(1, window.scrollY / docMax));

    if (railPlayhead) railPlayhead.style.width = `${(globalP * 100).toFixed(2)}%`;
    const railTarget = Math.min(railEvents.length - 1, Math.floor(globalP * railEvents.length));
    if (railTarget !== activeRailIdx) updateRailSelection(railTarget, false);

    // Stage 2 VoNR sync
    const vp = readScrollProgress(vonrSection);
    const vIdx = Math.min(vonrEvents.length - 1, Math.floor(vp * vonrEvents.length));
    if (vIdx !== currentVonrIdx && vonrEvents.length) renderVonrStep(vIdx);

    // Stage 3 Peak sync
    const pp = readScrollProgress(peakSection);
    const peakEvs = (SCENARIOS[peakMode] && SCENARIOS[peakMode].events) || [];
    const pIdx = Math.min(peakEvs.length - 1, Math.floor(pp * peakEvs.length));
    if (pIdx !== peakIdx && peakEvs.length) renderPeak(pIdx);

    // Active top stage nav
    let activeStage = "workbench";
    const mid = window.innerHeight * 0.35;
    stageSections.forEach((sec) => {
      const r = sec.getBoundingClientRect();
      if (r.top <= mid && r.bottom >= 80) {
        activeStage = sec.getAttribute("data-stage-section") || activeStage;
      }
    });
    navLinks.forEach((a) => a.classList.toggle("active", a.getAttribute("data-stage") === activeStage));
  }

  let rafScroll = false;
  window.addEventListener("scroll", () => {
    if (!rafScroll) {
      rafScroll = true;
      window.requestAnimationFrame(() => {
        rafScroll = false;
        onScrollSync();
      });
    }
  }, { passive: true });
  onScrollSync();
})();
