/* Emu5G Quiet Engineering Showcase Controller (10 Real 3GPP Scenarios, Default: UE Power-On) */
(function () {
  const SCENARIOS = window.EMU5G_SCENARIOS || {};
  const PROOFS = window.EMU5G_PCAP_PROOFS || [];
  const SVG_NS = "http://www.w3.org/2000/svg";

  let activeScnId = "power_on";
  let releasedCount = 1;
  let selectedIdx = 0;
  let playTimer = null;

  function isDark() {
    return (document.documentElement.getAttribute("data-theme") || "light") === "dark";
  }

  function ifaceColor(iface) {
    const s = (iface || "").toLowerCase();
    const dark = isDark();
    if (s.startsWith("uu")) return dark ? "#C4B5FD" : "#6D28D9";
    if (s.startsWith("n2") || s.startsWith("s1-mme") || s.startsWith("xn") || s.startsWith("x2") || s.startsWith("s6a")) return dark ? "#93C5FD" : "#1D4ED8";
    if (s.startsWith("sbi")) return dark ? "#6EE7B7" : "#047857";
    return dark ? "#FDBA74" : "#B45309";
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

  // Theme (Default: Light)
  try {
    const saved = window.localStorage.getItem("emu5g-theme");
    if (saved === "light" || saved === "dark") {
      document.documentElement.setAttribute("data-theme", saved);
    }
  } catch (e) {}

  document.getElementById("showcase-theme-btn")?.addEventListener("click", () => {
    const next = isDark() ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", next);
    try { window.localStorage.setItem("emu5g-theme", next); } catch (e) {}
    renderSequence();
  });

  function stopPlayback() {
    if (playTimer) {
      clearInterval(playTimer);
      playTimer = null;
    }
    const playBtn = document.getElementById("wb-btn-play");
    if (playBtn) playBtn.textContent = "Tự chạy";
  }

  function renderScenarioList() {
    const list = document.getElementById("wb-scenario-list");
    if (!list) return;
    list.innerHTML = "";
    Object.values(SCENARIOS).forEach((scn) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "wb-scn-btn" + (scn.id === activeScnId ? " active" : "");
      btn.setAttribute("role", "option");
      btn.setAttribute("aria-selected", scn.id === activeScnId ? "true" : "false");
      btn.innerHTML = `
        <span class="wb-scn-name">${scn.title}</span>
        <span class="wb-scn-meta">${scn.badge}</span>
      `;
      btn.addEventListener("click", () => selectScenario(scn.id, false));
      list.appendChild(btn);
    });
  }

  function renderInspector(ev) {
    if (!ev) return;
    const set = (id, val) => { const el = document.getElementById(id); if (el) el.textContent = val; };
    set("wb-iface-meta", `${ev.interface} · ${ev.protocol}`);
    set("wb-msg-name", `${ev.seq}. ${ev.src} -> ${ev.dst}: ${ev.name}`);
    set("wb-msg-clause", ev.clause || "3GPP Rel-16");
    set("wb-msg-expl", ev.explanation || "");
    set("wb-msg-tree", JSON.stringify(ev.decode_tree || {}, null, 2));
    set("wb-msg-hex", formatHexDump(ev.raw_hex));
    set("wb-ue-rrc", ev.ue_rrc || "RRC_CONNECTED");
    set("wb-ue-mm", ev.ue_mm || "5GMM-REGISTERED");
  }

  function renderSequence() {
    const svg = document.getElementById("wb-seq-svg");
    const scn = SCENARIOS[activeScnId];
    if (!svg || !scn) return;
    while (svg.firstChild) svg.removeChild(svg.firstChild);

    const visible = (scn.events || []).slice(0, releasedCount);
    const entities = [];
    (scn.events || []).forEach((ev) => {
      if (ev.src && !entities.includes(ev.src)) entities.push(ev.src);
      if (ev.dst && !entities.includes(ev.dst)) entities.push(ev.dst);
    });

    const dark = isDark();
    const width = Math.max(660, entities.length * 145);
    const rowH = 44;
    const headH = 62;
    const totalH = Math.max(380, headH + visible.length * rowH + 34);
    svg.setAttribute("width", width);
    svg.setAttribute("height", totalH);
    svg.setAttribute("viewBox", `0 0 ${width} ${totalH}`);

    const colW = width / (entities.length + 1);
    const xMap = {};
    entities.forEach((e, i) => { xMap[e] = Math.round((i + 1) * colW); });

    const defs = document.createElementNS(SVG_NS, "defs");
    ["uu", "n2", "sbi", "gtp"].forEach((k) => {
      const m = document.createElementNS(SVG_NS, "marker");
      m.setAttribute("id", `wb-m-${k}`);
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
      box.setAttribute("x", x - 40); box.setAttribute("y", 10);
      box.setAttribute("width", 80); box.setAttribute("height", 26); box.setAttribute("rx", 4);
      box.setAttribute("fill", dark ? "#20242B" : "#F8F9FA");
      box.setAttribute("stroke", dark ? "#3E4552" : "#CBD1DA");
      svg.appendChild(box);

      const t = document.createElementNS(SVG_NS, "text");
      t.setAttribute("x", x); t.setAttribute("y", 27);
      t.setAttribute("text-anchor", "middle");
      t.setAttribute("font-size", "12"); t.setAttribute("font-weight", "600");
      t.setAttribute("font-family", "Consolas, monospace");
      t.setAttribute("fill", dark ? "#ECEFF4" : "#111827");
      t.textContent = ent;
      svg.appendChild(t);

      const l = document.createElementNS(SVG_NS, "line");
      l.setAttribute("x1", x); l.setAttribute("y1", 36);
      l.setAttribute("x2", x); l.setAttribute("y2", totalH - 14);
      l.setAttribute("stroke", dark ? "#2B303A" : "#D1D5DB");
      l.setAttribute("stroke-dasharray", "3,3");
      svg.appendChild(l);
    });

    visible.forEach((ev, idx) => {
      const y = headH + idx * rowH;
      const x1 = xMap[ev.src] || 70;
      const x2 = xMap[ev.dst] || 210;
      const col = ifaceColor(ev.interface);
      const s = (ev.interface || "").toLowerCase();
      const mk = s.startsWith("uu") ? "uu" : (s.startsWith("sbi") ? "sbi" : (s.startsWith("n2") || s.startsWith("s1-mme") || s.startsWith("x") || s.startsWith("s6") ? "n2" : "gtp"));

      const g = document.createElementNS(SVG_NS, "g");
      g.style.cursor = "pointer";
      g.addEventListener("click", () => {
        selectedIdx = idx;
        renderSequence();
        renderInspector(ev);
      });

      if (idx === selectedIdx) {
        const hl = document.createElementNS(SVG_NS, "rect");
        hl.setAttribute("x", 8); hl.setAttribute("y", y - 22);
        hl.setAttribute("width", width - 16); hl.setAttribute("height", 32); hl.setAttribute("rx", 4);
        hl.setAttribute("fill", dark ? "rgba(96, 165, 250, 0.12)" : "#EFF4FF");
        g.appendChild(hl);
      }

      const line = document.createElementNS(SVG_NS, "line");
      line.setAttribute("x1", x1); line.setAttribute("y1", y);
      line.setAttribute("x2", x2); line.setAttribute("y2", y);
      line.setAttribute("stroke", col); line.setAttribute("stroke-width", idx === selectedIdx ? "2.2" : "1.5");
      line.setAttribute("marker-end", `url(#wb-m-${mk})`);
      g.appendChild(line);

      const lbl = document.createElementNS(SVG_NS, "text");
      lbl.setAttribute("x", (x1 + x2) / 2); lbl.setAttribute("y", y - 7);
      lbl.setAttribute("text-anchor", "middle");
      lbl.setAttribute("font-size", "11.5"); lbl.setAttribute("font-weight", idx === selectedIdx ? "700" : "500");
      lbl.setAttribute("font-family", "Consolas, monospace");
      lbl.setAttribute("fill", dark ? "#ECEFF4" : "#111827");
      const shortName = ev.name.length > 52 ? ev.name.slice(0, 50) + "..." : ev.name;
      lbl.textContent = `${ev.seq}. ${shortName}`;
      g.appendChild(lbl);
      svg.appendChild(g);
    });

    const counter = document.getElementById("wb-step-counter");
    if (counter) counter.textContent = `${releasedCount} / ${(scn.events || []).length}`;
  }

  function selectScenario(id, startAtOne) {
    const scn = SCENARIOS[id];
    if (!scn) return;
    stopPlayback();
    activeScnId = id;
    const total = (scn.events || []).length;
    releasedCount = startAtOne ? 1 : total;
    selectedIdx = releasedCount - 1;

    renderScenarioList();
    const set = (elId, val) => { const el = document.getElementById(elId); if (el) el.textContent = val; };
    set("wb-scn-title", scn.title);
    set("wb-scn-summary", scn.summary);
    set("wb-pcap-name", `${scn.pcap} (${scn.frames} frames)`);
    set("cmd-scn-pytest", scn.testCmd);
    set("cmd-scn-tshark", scn.tsharkCmd);

    const openLink = document.getElementById("wb-open-studio");
    if (openLink) openLink.setAttribute("href", `./studio.html?scenario=${encodeURIComponent(id)}`);

    renderSequence();
    if (total > 0) renderInspector(scn.events[selectedIdx]);
  }

  document.getElementById("wb-btn-reset")?.addEventListener("click", () => {
    selectScenario(activeScnId, true);
  });

  document.getElementById("wb-btn-step")?.addEventListener("click", () => {
    const scn = SCENARIOS[activeScnId];
    if (!scn) return;
    const total = scn.events.length;
    if (releasedCount < total) {
      releasedCount++;
    } else {
      releasedCount = 1;
    }
    selectedIdx = releasedCount - 1;
    renderSequence();
    renderInspector(scn.events[selectedIdx]);
  });

  document.getElementById("wb-btn-play")?.addEventListener("click", () => {
    if (playTimer) {
      stopPlayback();
      return;
    }
    const scn = SCENARIOS[activeScnId];
    if (!scn) return;
    if (releasedCount >= scn.events.length) {
      releasedCount = 1;
      selectedIdx = 0;
      renderSequence();
      renderInspector(scn.events[0]);
    }
    const playBtn = document.getElementById("wb-btn-play");
    if (playBtn) playBtn.textContent = "Dừng lại";
    playTimer = setInterval(() => {
      if (releasedCount < scn.events.length) {
        releasedCount++;
        selectedIdx = releasedCount - 1;
        renderSequence();
        renderInspector(scn.events[selectedIdx]);
      } else {
        stopPlayback();
      }
    }, 950);
  });

  // Render PCAP Proof Table
  const tbody = document.getElementById("pcap-proof-tbody");
  if (tbody) {
    tbody.innerHTML = "";
    PROOFS.forEach((row) => {
      const tr = document.createElement("tr");
      tr.innerHTML = `
        <td>${row.suite}</td>
        <td class="cell-mono">${row.name}</td>
        <td class="cell-mono">${row.frames}</td>
        <td class="cell-ok">${row.malformed}</td>
        <td class="cell-ok">${row.badCrc}</td>
        <td class="cell-mono">${row.highlight}</td>
      `;
      tbody.appendChild(tr);
    });
  }

  // Copy buttons
  document.querySelectorAll(".copy-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const el = document.getElementById(btn.getAttribute("data-copy-target"));
      if (!el || !navigator.clipboard) return;
      navigator.clipboard.writeText(el.textContent || "").then(() => {
        const orig = btn.textContent;
        btn.textContent = "Đã sao chép";
        setTimeout(() => { btn.textContent = orig; }, 1400);
      });
    });
  });

  // Start immediately on Scenario 1 (UE Power-On) showing all steps clearly (or click "Bật máy lại" / "Tự chạy")
  selectScenario("power_on", false);
})();
