// Emu5G Real-time Dashboard & Simulation Map (Tasks T0.3b & T9.2)

(function() {

    let ws = null;

    let events = [];

    const SVG_NS = "http://www.w3.org/2000/svg";
    const VIETTEL_BAND_PRESETS = {
        n41: { cell_type: "gnb", band: "n41", fc_ghz: 2.55, tx_power_dbm: 46.0 },
        n28: { cell_type: "gnb", band: "n28", fc_ghz: 0.773, tx_power_dbm: 43.0 },
        b3:  { cell_type: "enb", band: "b3",  fc_ghz: 1.835, tx_power_dbm: 46.0 },
        b1:  { cell_type: "enb", band: "b1",  fc_ghz: 2.14,  tx_power_dbm: 46.0 },
        b8:  { cell_type: "enb", band: "b8",  fc_ghz: 0.945, tx_power_dbm: 43.0 },
        b28: { cell_type: "enb", band: "b28", fc_ghz: 0.773, tx_power_dbm: 43.0 }
    };
    const VALID_LIVE_SUPIS = [
        "imsi-001010000000001",
        "imsi-001010000000002",
        "imsi-274012001002086"
    ];
    const LIVE_MODE_LABELS = {
        sa: "5G SA (SSB Beam)",
        nsa: "5G NSA (EN-DC)",
        lte_only: "4G LTE Only"
    };



    function isDarkTheme() {

        return (document.documentElement.getAttribute("data-theme") || "light") === "dark";

    }



    function getCanvasPalette() {

        if (isDarkTheme()) {

            return {

                bg: "#0B1017",

                gridMinor: "#16202D",

                gridAxis: "#2D4057",

                axisText: "#7D92AA",

                originText: "#F87171",

                originDot: "#F87171",

                gnb: "#38BDF8",

                enb: "#34D399",

                link: "#38BDF8",

                waypoint: "#FB923C",

                waypointText: "#FDBA74",

                ringStroke: "#0B1017",

                labelBg: "rgba(17, 23, 32, 0.92)",

                labelBorder: "#32455D",

                labelText: "#E6EDF5",

                mdtStroke: "#0B1017",

                mdtText: "#CBD5E1",

                ueConn: "#34D399",

                ueInact: "#FBBF24",

                ueIdle: "#94A3B8",

                selCell: "#FB923C",

                selUe: "#38BDF8"

            };

        }

        return {

            bg: "#F8FAFC",

            gridMinor: "#E2E8F0",

            gridAxis: "#94A3B8",

            axisText: "#475569",

            originText: "#DC2626",

            originDot: "#DC2626",

            gnb: "#1D4ED8",

            enb: "#059669",

            link: "#0369A1",

            waypoint: "#C2410C",

            waypointText: "#9A3412",

            ringStroke: "#FFFFFF",

            labelBg: "rgba(255, 255, 255, 0.94)",

            labelBorder: "#CBD5E1",

            labelText: "#0F172A",

            mdtStroke: "#0F172A",

            mdtText: "#0F172A",

            ueConn: "#059669",

            ueInact: "#D97706",

            ueIdle: "#64748B",

            selCell: "#EA580C",

            selUe: "#1D4ED8"

        };

    }



    function setButtonLabel(btn, text) {

        if (!btn) return;

        const lbl = btn.querySelector(".btn-label");

        if (lbl) lbl.textContent = text;

        else btn.textContent = text;

    }



    function applyTheme(theme) {

        const next = theme === "light" ? "light" : "dark";

        document.documentElement.setAttribute("data-theme", next);

        try { window.localStorage.setItem("emu5g-theme", next); } catch (e) {}

        if (window.simMap) window.simMap.requestRender();

        if (currentTab === "sequence") renderDiagram();

    }



    // -------------------------------------------------------------------------

    // TAB MANAGEMENT

    // -------------------------------------------------------------------------

    let currentTab = "map";



    function switchTab(tab) {

        currentTab = tab;

        const tabs = ["map", "procedures", "sequence"];

        tabs.forEach(t => {

            const btn = document.getElementById(`tab-btn-${t}`);

            const view = document.getElementById(`tab-content-${t}`);

            if (btn) {

                btn.classList.toggle("active", t === tab);

                btn.setAttribute("aria-selected", t === tab ? "true" : "false");

            }

            if (view) view.classList.toggle("active", t === tab);

        });



        if (tab === "map" && window.simMap) {

            window.simMap.resize();

        } else if (tab === "procedures" && window.procInspector) {

            window.procInspector.fetchProcedures();

        } else if (tab === "sequence") {

            renderDiagram();

        }

    }



    // -------------------------------------------------------------------------

    // SIMULATION MAP (Flat Meter Grid, Drag & Drop, Keyboard, Heatmap)

    // -------------------------------------------------------------------------

    class SimulationMap {

        constructor(canvasId) {

            this.canvas = document.getElementById(canvasId);

            if (!this.canvas) return;

            this.ctx = this.canvas.getContext("2d");



            this.cells = {};

            this.ues = {};

            this.selectedEntity = null; // {type: 'cell'|'ue', id: string}

            this.activeUeId = null;



            // Coordinate transformation: center of canvas is (panX, panY) in meters

            this.panX = 0.0;

            this.panY = 0.0;

            this.scale = 0.8; // pixels per meter (default: 100m = 80px)

            this.minScale = 0.05;

            this.maxScale = 5.0;



            this.showHeatmap = false;

            this.heatmapData = null;

            this.showMdtLayer = true;

            this.mdtLogs = [];

            this.waypointMode = false;
            this.scanReportsByUe = {};
            this.noticeMessage = "";



            this.isDragging = false;

            this.isPanning = false;

            this.dragTarget = null;

            this.dragStartScreen = [0, 0];

            this.dragStartWorld = [0, 0];



            this.initListeners();

            this.resize();

        }



        resize() {

            if (!this.canvas) return;

            const container = this.canvas.parentElement;

            const rect = container ? container.getBoundingClientRect() : { width: 1200, height: 650 };

            const dpr = window.devicePixelRatio || 1;

            const w = Math.max(600, Math.floor(rect.width));

            const h = Math.max(400, Math.floor(rect.height || 650));



            this.canvas.width = w * dpr;

            this.canvas.height = h * dpr;

            this.canvas.style.width = w + "px";

            this.canvas.style.height = h + "px";



            this.ctx.resetTransform ? this.ctx.resetTransform() : this.ctx.setTransform(1, 0, 0, 1, 0, 0);

            this.ctx.scale(dpr, dpr);

            this.viewWidth = w;

            this.viewHeight = h;

            this.requestRender();

        }



        worldToScreen(wx, wy) {

            const sx = this.viewWidth / 2 + (wx - this.panX) * this.scale;

            const sy = this.viewHeight / 2 - (wy - this.panY) * this.scale;

            return [sx, sy];

        }



        screenToWorld(sx, sy) {

            const wx = this.panX + (sx - this.viewWidth / 2) / this.scale;

            const wy = this.panY - (sy - this.viewHeight / 2) / this.scale;

            return [wx, wy];

        }



        requestRender() {

            if (!this._renderPending) {

                this._renderPending = true;

                window.requestAnimationFrame(() => {

                    this._renderPending = false;

                    this.render();

                });

            }

        }



        render() {

            if (!this.ctx) return;

            const ctx = this.ctx;

            const w = this.viewWidth;

            const h = this.viewHeight;

            const pal = getCanvasPalette();



            // 1. Clear background

            ctx.fillStyle = pal.bg;

            ctx.fillRect(0, 0, w, h);



            // 2. Draw Heatmap (if active)

            if (this.showHeatmap && this.heatmapData && this.heatmapData.grid) {

                this.renderHeatmap(ctx);

            }



            // 3. Draw Flat Meter Grid

            this.renderGrid(ctx, w, h, pal);



            // 3b. Draw MDT RSRP Layer (if active)

            if (this.showMdtLayer && this.mdtLogs && this.mdtLogs.length > 0) {

                this.renderMdtLayer(ctx, pal);

            }



            // 3c. Draw Active 5G SSB Beam Wedges (8 directional beams #0..#7)
            Object.values(this.ues).forEach(ue => {
                if (ue.ssb_beam_idx === null || ue.ssb_beam_idx === undefined) return;
                const targetPci = (ue.mode === "nsa" && ue.secondary_cell !== null && ue.secondary_cell !== undefined)
                    ? ue.secondary_cell
                    : ue.serving_cell;
                const gnb = Object.values(this.cells).find(c => c.pci === targetPci && (c.cell_type || "gnb").toLowerCase() === "gnb");
                if (gnb) {
                    const [cx, cy] = this.worldToScreen(gnb.pos[0], gnb.pos[1]);
                    const radius = Math.max(42, 165 * this.scale);
                    const sectorDeg = 45.0;
                    const startCanvas = -((ue.ssb_beam_idx + 1) * sectorDeg) * Math.PI / 180;
                    const endCanvas = -(ue.ssb_beam_idx * sectorDeg) * Math.PI / 180;
                    ctx.save();
                    ctx.beginPath();
                    ctx.moveTo(cx, cy);
                    ctx.arc(cx, cy, radius, startCanvas, endCanvas);
                    ctx.closePath();
                    ctx.fillStyle = isDarkTheme() ? "rgba(56, 189, 248, 0.16)" : "rgba(29, 78, 216, 0.13)";
                    ctx.fill();
                    ctx.strokeStyle = isDarkTheme() ? "rgba(56, 189, 248, 0.55)" : "rgba(29, 78, 216, 0.45)";
                    ctx.lineWidth = 1.2;
                    ctx.stroke();
                    const midRad = (startCanvas + endCanvas) / 2;
                    ctx.font = "600 10.5px Consolas, monospace";
                    ctx.fillStyle = isDarkTheme() ? "#93C5FD" : "#1D4ED8";
                    ctx.textAlign = "center";
                    ctx.textBaseline = "middle";
                    ctx.fillText(`SSB #${ue.ssb_beam_idx}`, cx + Math.cos(midRad) * radius * 0.68, cy + Math.sin(midRad) * radius * 0.68);
                    ctx.restore();
                }
            });

            // 3d. Draw Secondary 5G SCG Links for NSA Dual Connectivity
            Object.values(this.ues).forEach(ue => {
                if (ue.mode === "nsa" && ue.secondary_cell !== null && ue.secondary_cell !== undefined) {
                    const scg = Object.values(this.cells).find(c => c.pci === ue.secondary_cell);
                    if (scg) {
                        const [ueX, ueY] = this.worldToScreen(ue.pos[0], ue.pos[1]);
                        const [sx, sy] = this.worldToScreen(scg.pos[0], scg.pos[1]);
                        ctx.save();
                        ctx.setLineDash([7, 3]);
                        ctx.strokeStyle = isDarkTheme() ? "#FB923C" : "#C2410C";
                        ctx.lineWidth = 2.0;
                        ctx.beginPath();
                        ctx.moveTo(ueX, ueY);
                        ctx.lineTo(sx, sy);
                        ctx.stroke();
                        ctx.restore();
                    }
                }
            });

            // 4. Draw Serving Cell Connections (Dashed line)

            ctx.save();

            ctx.setLineDash([5, 4]);

            ctx.strokeStyle = pal.link;

            ctx.lineWidth = 1.6;

            Object.values(this.ues).forEach(ue => {

                if (ue.serving_cell !== null && ue.serving_cell !== undefined) {

                    const cell = Object.values(this.cells).find(c => c.pci === ue.serving_cell);

                    if (cell) {

                        const [ueX, ueY] = this.worldToScreen(ue.pos[0], ue.pos[1]);

                        const [cellX, cellY] = this.worldToScreen(cell.pos[0], cell.pos[1]);

                        ctx.beginPath();

                        ctx.moveTo(ueX, ueY);

                        ctx.lineTo(cellX, cellY);

                        ctx.stroke();

                    }

                }

            });

            ctx.restore();



            // 5. Draw Waypoint Trajectories

            ctx.save();

            Object.values(this.ues).forEach(ue => {

                if (ue.waypoints && ue.waypoints.length > 0) {

                    ctx.strokeStyle = pal.waypoint;

                    ctx.lineWidth = 1.8;

                    ctx.setLineDash([6, 3]);

                    ctx.beginPath();

                    const [startSx, startSy] = this.worldToScreen(ue.pos[0], ue.pos[1]);

                    ctx.moveTo(startSx, startSy);

                    ue.waypoints.forEach(wp => {

                        const [wx, wy] = this.worldToScreen(wp[0], wp[1]);

                        ctx.lineTo(wx, wy);

                    });

                    ctx.stroke();



                    ctx.setLineDash([]);

                    ue.waypoints.forEach((wp, idx) => {

                        const [wx, wy] = this.worldToScreen(wp[0], wp[1]);

                        ctx.fillStyle = pal.waypoint;

                        ctx.beginPath();

                        ctx.arc(wx, wy, 4, 0, Math.PI * 2);

                        ctx.fill();

                        ctx.font = "600 10px Consolas, monospace";

                        ctx.fillStyle = pal.waypointText;

                        ctx.fillText(`WP${idx + 1}`, wx + 7, wy - 4);

                    });

                }

            });

            ctx.restore();



            // 6. Draw Base Stations (gNB / eNB)

            Object.values(this.cells).forEach(cell => {

                const [cx, cy] = this.worldToScreen(cell.pos[0], cell.pos[1]);

                const isGnb = (cell.cell_type || "gnb").toLowerCase() === "gnb";

                const baseColor = isGnb ? pal.gnb : pal.enb;



                // Calibrated radar range rings

                ctx.save();

                ctx.strokeStyle = baseColor;

                ctx.globalAlpha = isDarkTheme() ? 0.28 : 0.34;

                ctx.lineWidth = 1;

                ctx.setLineDash([3, 5]);

                ctx.beginPath();

                ctx.arc(cx, cy, Math.max(20, 250 * this.scale), 0, Math.PI * 2);

                ctx.stroke();

                ctx.globalAlpha = isDarkTheme() ? 0.14 : 0.18;

                ctx.beginPath();

                ctx.arc(cx, cy, Math.max(12, 125 * this.scale), 0, Math.PI * 2);

                ctx.stroke();

                ctx.restore();



                // Vector tower glyph (no emoji)

                ctx.save();

                ctx.fillStyle = baseColor;

                ctx.beginPath();

                ctx.arc(cx, cy, 13, 0, Math.PI * 2);

                ctx.fill();

                ctx.strokeStyle = pal.ringStroke;

                ctx.lineWidth = 2;

                ctx.stroke();



                ctx.strokeStyle = isDarkTheme() ? "#06131E" : "#FFFFFF";

                ctx.lineWidth = 1.6;

                ctx.lineCap = "round";

                ctx.lineJoin = "round";

                ctx.beginPath();

                ctx.moveTo(cx, cy - 5);

                ctx.lineTo(cx, cy + 5);

                ctx.moveTo(cx - 4, cy + 5);

                ctx.lineTo(cx + 4, cy + 5);

                ctx.moveTo(cx - 4, cy - 3);

                ctx.lineTo(cx, cy - 5.5);

                ctx.lineTo(cx + 4, cy - 3);

                ctx.stroke();



                ctx.font = "600 11px Consolas, monospace";

                ctx.textAlign = "center";

                ctx.textBaseline = "middle";

                const label = `${cell.id.toUpperCase()} · PCI ${cell.pci} · ${cell.band}`;

                const textWidth = ctx.measureText(label).width;

                ctx.fillStyle = pal.labelBg;

                ctx.fillRect(cx - textWidth / 2 - 7, cy - 29, textWidth + 14, 18);

                ctx.strokeStyle = pal.labelBorder;

                ctx.lineWidth = 1;

                ctx.strokeRect(cx - textWidth / 2 - 7, cy - 29, textWidth + 14, 18);

                ctx.fillStyle = pal.labelText;

                ctx.fillText(label, cx, cy - 20);



                if (this.selectedEntity && this.selectedEntity.type === "cell" && this.selectedEntity.id === cell.id) {

                    ctx.strokeStyle = pal.selCell;

                    ctx.lineWidth = 2.2;

                    ctx.beginPath();

                    ctx.arc(cx, cy, 17, 0, Math.PI * 2);

                    ctx.stroke();

                }

                ctx.restore();

            });



            // 7. Draw UEs

            Object.values(this.ues).forEach(ue => {

                const [ux, uy] = this.worldToScreen(ue.pos[0], ue.pos[1]);

                let ueColor = pal.ueIdle;

                const st = (ue.state || "").toUpperCase();

                const mm = (ue.fgmm_state || "").toUpperCase();

                if (st === "RRC_CONNECTED" || mm.includes("REGISTERED")) {

                    ueColor = pal.ueConn;

                } else if (st === "RRC_INACTIVE") {

                    ueColor = pal.ueInact;

                }



                ctx.save();

                ctx.fillStyle = ueColor;

                ctx.beginPath();

                ctx.arc(ux, uy, 9, 0, Math.PI * 2);

                ctx.fill();

                ctx.strokeStyle = pal.ringStroke;

                ctx.lineWidth = 2;

                ctx.stroke();



                const isSelected = (this.selectedEntity && this.selectedEntity.type === "ue" && this.selectedEntity.id === ue.id)

                    || (this.activeUeId === ue.id);

                if (isSelected) {

                    ctx.strokeStyle = pal.selUe;

                    ctx.lineWidth = 2.2;

                    ctx.beginPath();

                    ctx.arc(ux, uy, 14, 0, Math.PI * 2);

                    ctx.stroke();

                }



                ctx.font = "600 11px Consolas, monospace";

                ctx.textAlign = "center";

                ctx.textBaseline = "middle";

                const ueLabel = `${ue.id} (${ue.rsrp_dbm ? ue.rsrp_dbm.toFixed(1) : '-'} dBm)`;

                const ueTextWidth = ctx.measureText(ueLabel).width;

                ctx.fillStyle = pal.labelBg;

                ctx.fillRect(ux - ueTextWidth / 2 - 7, uy + 14, ueTextWidth + 14, 18);

                ctx.strokeStyle = pal.labelBorder;

                ctx.lineWidth = 1;

                ctx.strokeRect(ux - ueTextWidth / 2 - 7, uy + 14, ueTextWidth + 14, 18);

                ctx.fillStyle = pal.labelText;

                ctx.fillText(ueLabel, ux, uy + 23);

                ctx.restore();

            });

        }



        _rsrpToColor(rsrp) {

            if (rsrp >= -80) return "#22c55e";

            if (rsrp >= -95) return "#eab308";

            if (rsrp >= -110) return "#f97316";

            return "#ef4444";

        }



        renderMdtLayer(ctx, pal) {

            const p = pal || getCanvasPalette();

            ctx.save();

            this.mdtLogs.forEach(entry => {

                const [mx, my] = this.worldToScreen(entry.x, entry.y);

                const color = this._rsrpToColor(entry.rsrp);

                const isLogged = entry.mdt_type === "logged";

                ctx.fillStyle = color;

                ctx.strokeStyle = p.mdtStroke;

                ctx.lineWidth = 1.5;

                ctx.beginPath();

                if (isLogged) {

                    const r = 6.5;

                    ctx.moveTo(mx, my - r);

                    ctx.lineTo(mx + r, my);

                    ctx.lineTo(mx, my + r);

                    ctx.lineTo(mx - r, my);

                    ctx.closePath();

                } else {

                    ctx.arc(mx, my, 6, 0, Math.PI * 2);

                }

                ctx.fill();

                ctx.stroke();



                ctx.font = "600 10px Consolas, monospace";

                ctx.textAlign = "left";

                ctx.textBaseline = "middle";

                ctx.fillStyle = p.mdtText;

                const tag = isLogged ? "L" : "I";

                const rsrpTxt = typeof entry.rsrp === "number" ? entry.rsrp.toFixed(0) : "-";

                ctx.fillText(`MDT[${tag}] ${rsrpTxt} dBm`, mx + 9, my);

            });

            ctx.restore();

        }



        renderGrid(ctx, w, h, pal) {

            const p = pal || getCanvasPalette();

            ctx.save();

            ctx.lineWidth = 0.6;



            let step = 100;

            if (this.scale < 0.2) step = 500;

            if (this.scale < 0.08) step = 1000;



            const [minWorldX, maxWorldY] = this.screenToWorld(0, 0);

            const [maxWorldX, minWorldY] = this.screenToWorld(w, h);



            const startX = Math.floor(minWorldX / step) * step;

            const endX = Math.ceil(maxWorldX / step) * step;

            const startY = Math.floor(minWorldY / step) * step;

            const endY = Math.ceil(maxWorldY / step) * step;



            for (let wx = startX; wx <= endX; wx += step) {

                const [sx] = this.worldToScreen(wx, 0);

                const isAxis = (wx === 0);

                ctx.strokeStyle = isAxis ? p.gridAxis : p.gridMinor;

                ctx.lineWidth = isAxis ? 1.2 : 0.6;

                ctx.beginPath();

                ctx.moveTo(sx, 0);

                ctx.lineTo(sx, h);

                ctx.stroke();



                if (wx % (step * 2) === 0 || isAxis) {

                    ctx.font = "10px Consolas, monospace";

                    ctx.fillStyle = p.axisText;

                    ctx.fillText(`${wx}m`, sx + 4, h - 8);

                }

            }



            for (let wy = startY; wy <= endY; wy += step) {

                const [, sy] = this.worldToScreen(0, wy);

                const isAxis = (wy === 0);

                ctx.strokeStyle = isAxis ? p.gridAxis : p.gridMinor;

                ctx.lineWidth = isAxis ? 1.2 : 0.6;

                ctx.beginPath();

                ctx.moveTo(0, sy);

                ctx.lineTo(w, sy);

                ctx.stroke();



                if (wy % (step * 2) === 0 || isAxis) {

                    ctx.font = "10px Consolas, monospace";

                    ctx.fillStyle = p.axisText;

                    ctx.fillText(`${wy}m`, 6, sy - 4);

                }

            }



            const [ox, oy] = this.worldToScreen(0, 0);

            if (ox >= 0 && ox <= w && oy >= 0 && oy <= h) {

                ctx.fillStyle = p.originDot;

                ctx.beginPath();

                ctx.arc(ox, oy, 3, 0, Math.PI * 2);

                ctx.fill();

                ctx.font = "600 10.5px Consolas, monospace";

                ctx.fillStyle = p.originText;

                ctx.fillText("(0,0)m", ox + 6, oy - 5);

            }



            ctx.restore();

        }



        renderHeatmap(ctx) {

            const data = this.heatmapData;

            if (!data.grid || !data.xs || !data.ys) return;



            const xs = data.xs;

            const ys = data.ys;

            const step = data.step_m;



            ctx.save();

            for (let i = 0; i < ys.length; i++) {

                const wy = ys[i];

                for (let j = 0; j < xs.length; j++) {

                    const wx = xs[j];

                    const rsrp = data.grid[i][j];



                    // Color based on RSRP

                    let r, g, b, a = 0.28;

                    if (rsrp >= -80.0) {

                        r = 46; g = 139; b = 87; // Strong (Green)

                    } else if (rsrp >= -95.0) {

                        r = 212; g = 160; b = 23; // Good (Yellow-Gold)

                    } else if (rsrp >= -110.0) {

                        r = 255; g = 140; b = 0; // Fair (Orange)

                    } else {

                        r = 220; g = 20; b = 60; // Weak / Edge (Red)

                    }



                    const [sx1, sy1] = this.worldToScreen(wx - step / 2, wy + step / 2);

                    const [sx2, sy2] = this.worldToScreen(wx + step / 2, wy - step / 2);

                    const bw = Math.abs(sx2 - sx1);

                    const bh = Math.abs(sy2 - sy1);



                    ctx.fillStyle = `rgba(${r}, ${g}, ${b}, ${a})`;

                    ctx.fillRect(sx1, sy1, bw, bh);

                }

            }

            ctx.restore();

        }



        findEntityAt(sx, sy) {

            // Hit test: checks UEs first (smaller, clickable), then Cells

            for (const ue of Object.values(this.ues)) {

                const [ux, uy] = this.worldToScreen(ue.pos[0], ue.pos[1]);

                const dist = Math.hypot(sx - ux, sy - uy);

                if (dist <= 15) {

                    return { type: "ue", entity: ue };

                }

            }

            for (const cell of Object.values(this.cells)) {

                const [cx, cy] = this.worldToScreen(cell.pos[0], cell.pos[1]);

                const dist = Math.hypot(sx - cx, sy - cy);

                if (dist <= 20) {

                    return { type: "cell", entity: cell };

                }

            }

            return null;

        }



        initListeners() {

            const canvas = this.canvas;

            if (!canvas) return;



            window.addEventListener("resize", () => this.resize());



            // 1. Mouse Wheel Zoom

            canvas.addEventListener("wheel", (e) => {

                e.preventDefault();

                const rect = canvas.getBoundingClientRect();

                const sx = e.clientX - rect.left;

                const sy = e.clientY - rect.top;

                const [wxBefore, wyBefore] = this.screenToWorld(sx, sy);



                const zoomFactor = e.deltaY < 0 ? 1.15 : 0.87;

                this.scale = Math.max(this.minScale, Math.min(this.maxScale, this.scale * zoomFactor));



                // Maintain anchor point under mouse

                const [wxAfter, wyAfter] = this.screenToWorld(sx, sy);

                this.panX += (wxBefore - wxAfter);

                this.panY += (wyBefore - wyAfter);



                this.requestRender();

            }, { passive: false });



            // 2. Mouse Down

            canvas.addEventListener("mousedown", (e) => {

                if (e.button !== 0) return; // Only left-click

                const rect = canvas.getBoundingClientRect();

                const sx = e.clientX - rect.left;

                const sy = e.clientY - rect.top;

                const [wx, wy] = this.screenToWorld(sx, sy);



                // Waypoint mode check

                if (this.waypointMode && this.activeUeId && this.ues[this.activeUeId]) {

                    const ue = this.ues[this.activeUeId];

                    if (!ue.waypoints) ue.waypoints = [];

                    ue.waypoints.push([Math.round(wx), Math.round(wy)]);

                    this.updateUeMotionToServer(ue.id, ue.velocity || [0, 0], ue.waypoints);

                    this.updateEntityInspector();

                    this.requestRender();

                    return;

                }



                const hit = this.findEntityAt(sx, sy);

                if (hit) {

                    this.isDragging = true;

                    this.dragTarget = hit;

                    this.selectedEntity = { type: hit.type, id: hit.entity.id };

                    if (hit.type === "ue") {

                        this.setActiveUe(hit.entity.id);

                    }

                    this.updateEntityInspector();

                } else {

                    this.isPanning = true;

                    this.dragStartScreen = [sx, sy];

                    this.dragStartWorld = [this.panX, this.panY];

                }

                this.requestRender();

            });



            // 3. Mouse Move

            canvas.addEventListener("mousemove", (e) => {

                const rect = canvas.getBoundingClientRect();

                const sx = e.clientX - rect.left;

                const sy = e.clientY - rect.top;

                const [wx, wy] = this.screenToWorld(sx, sy);



                // Update coordinate toolbar badge

                const coordBadge = document.getElementById("cursor-coords");

                if (coordBadge) {

                    coordBadge.textContent = `Tọa độ: X=${Math.round(wx)} m, Y=${Math.round(wy)} m`;

                }



                if (this.isDragging && this.dragTarget) {

                    const target = this.dragTarget.entity;

                    target.pos = [Math.round(wx), Math.round(wy)];

                    this.updateEntityInspector();

                    this.requestRender();

                } else if (this.isPanning) {

                    const dx = (sx - this.dragStartScreen[0]) / this.scale;

                    const dy = (sy - this.dragStartScreen[1]) / this.scale;

                    this.panX = this.dragStartWorld[0] - dx;

                    this.panY = this.dragStartWorld[1] + dy;

                    this.requestRender();

                }

            });



            // 4. Mouse Up & Leave

            const endDragOrPan = () => {

                if (this.isDragging && this.dragTarget) {

                    const hit = this.dragTarget;

                    const target = hit.entity;

                    if (hit.type === "ue") {

                        this.updateUePositionToServer(target.id, target.pos[0], target.pos[1]);

                    } else if (hit.type === "cell") {

                        this.updateCellPositionToServer(target.id, target.pos[0], target.pos[1]);

                    }

                }

                this.isDragging = false;

                this.isPanning = false;

                this.dragTarget = null;

            };



            canvas.addEventListener("mouseup", endDragOrPan);

            canvas.addEventListener("mouseleave", endDragOrPan);



            // 5. Keyboard Navigation (Arrows & WASD)

            window.addEventListener("keydown", (e) => {

                if (currentTab !== "map" || !this.activeUeId) return;
                if (e.target && (e.target.tagName === "SELECT" || e.target.tagName === "INPUT" || e.target.tagName === "TEXTAREA")) return;

                const ue = this.ues[this.activeUeId];

                if (!ue) return;



                let dx = 0, dy = 0;

                const step = 10; // 10 meters per keystroke

                if (e.key === "ArrowUp" || e.key === "w" || e.key === "W") dy += step;

                else if (e.key === "ArrowDown" || e.key === "s" || e.key === "S") dy -= step;

                else if (e.key === "ArrowLeft" || e.key === "a" || e.key === "A") dx -= step;

                else if (e.key === "ArrowRight" || e.key === "d" || e.key === "D") dx += step;

                else return;



                e.preventDefault();

                ue.pos = [ue.pos[0] + dx, ue.pos[1] + dy];

                this.updateUePositionToServer(ue.id, ue.pos[0], ue.pos[1]);

                this.updateEntityInspector();

                this.requestRender();

            });



            // 6. UI Toolbar Buttons

            const btnZoomIn = document.getElementById("btn-zoom-in");

            if (btnZoomIn) {

                btnZoomIn.addEventListener("click", () => {

                    this.scale = Math.min(this.maxScale, this.scale * 1.25);

                    this.requestRender();

                });

            }



            const btnZoomOut = document.getElementById("btn-zoom-out");

            if (btnZoomOut) {

                btnZoomOut.addEventListener("click", () => {

                    this.scale = Math.max(this.minScale, this.scale * 0.8);

                    this.requestRender();

                });

            }



            const btnReset = document.getElementById("btn-reset-view");

            if (btnReset) {

                btnReset.addEventListener("click", () => {

                    this.panX = 0.0;

                    this.panY = 0.0;

                    this.scale = 0.8;

                    this.requestRender();

                });

            }



            const btnHeatmap = document.getElementById("btn-heatmap-toggle");

            if (btnHeatmap) {

                btnHeatmap.addEventListener("click", () => {

                    this.showHeatmap = !this.showHeatmap;

                    if (this.showHeatmap) {

                        setButtonLabel(btnHeatmap, "Lớp phủ RSRP: Bật");

                        btnHeatmap.classList.add("active");

                        this.fetchHeatmapGrid();

                    } else {

                        setButtonLabel(btnHeatmap, "Lớp phủ RSRP: Tắt");

                        btnHeatmap.classList.remove("active");

                        this.requestRender();

                    }

                });

            }



            const btnMdt = document.getElementById("btn-mdt-toggle");

            if (btnMdt) {

                btnMdt.addEventListener("click", () => {

                    this.showMdtLayer = !this.showMdtLayer;

                    if (this.showMdtLayer) {

                        setButtonLabel(btnMdt, "Lớp MDT RSRP: Bật");

                        btnMdt.classList.add("active");

                        this.fetchMdtLogs();

                    } else {

                        setButtonLabel(btnMdt, "Lớp MDT RSRP: Tắt");

                        btnMdt.classList.remove("active");

                        this.requestRender();

                    }

                });

            }



            const btnWaypoint = document.getElementById("btn-waypoint-mode");

            if (btnWaypoint) {

                btnWaypoint.addEventListener("click", () => {

                    this.waypointMode = !this.waypointMode;

                    if (this.waypointMode) {

                        setButtonLabel(btnWaypoint, "Chế độ Lộ trình: Bật");

                        btnWaypoint.classList.add("active");

                    } else {

                        setButtonLabel(btnWaypoint, "Chế độ Lộ trình: Tắt");

                        btnWaypoint.classList.remove("active");

                    }

                });

            }



            const btnClearWp = document.getElementById("btn-clear-waypoints");

            if (btnClearWp) {

                btnClearWp.addEventListener("click", () => {

                    if (this.activeUeId && this.ues[this.activeUeId]) {

                        const ue = this.ues[this.activeUeId];

                        ue.waypoints = [];

                        this.updateUeMotionToServer(ue.id, ue.velocity || [0, 0], []);

                        this.updateEntityInspector();

                        this.requestRender();

                    }

                });

            }



            const selectUe = document.getElementById("select-active-ue");

            if (selectUe) {

                selectUe.addEventListener("change", (e) => {

                    this.setActiveUe(e.target.value);

                });

            }



            // Clock control buttons

            const btnRun = document.getElementById("btn-clock-run");

            if (btnRun) {

                btnRun.addEventListener("click", () => {

                    if (ws && ws.readyState === WebSocket.OPEN) {

                        ws.send(JSON.stringify({ action: "run" }));

                    } else {

                        fetch("/api/world/clock/run", { method: "POST" });

                    }

                    this.updateClockStatus("Đang chạy (Running)");

                });

            }



            const btnPause = document.getElementById("btn-clock-pause");

            if (btnPause) {

                btnPause.addEventListener("click", () => {

                    if (ws && ws.readyState === WebSocket.OPEN) {

                        ws.send(JSON.stringify({ action: "pause" }));

                    } else {

                        fetch("/api/world/clock/pause", { method: "POST" });

                    }

                    this.updateClockStatus("Tạm dừng (Paused)");

                });

            }



            const btnClockStep = document.getElementById("btn-clock-step");

            if (btnClockStep) {

                btnClockStep.addEventListener("click", () => {

                    if (ws && ws.readyState === WebSocket.OPEN) {

                        ws.send(JSON.stringify({ action: "step", delta_ms: 10 }));

                    } else {

                        fetch("/api/world/clock/step", {

                            method: "POST",

                            headers: { "Content-Type": "application/json" },

                            body: JSON.stringify({ delta_ms: 10 })

                        });

                    }

                    this.updateClockStatus("Tiến +10ms");

                });
            }

            // Topology & RF Scan Buttons (Viettel Bands)
            const btnAddCell = document.getElementById("btn-add-cell");
            if (btnAddCell) {
                btnAddCell.addEventListener("click", () => this.addViettelCellToServer());
            }

            const btnAddUe = document.getElementById("btn-add-ue");
            if (btnAddUe) {
                btnAddUe.addEventListener("click", () => this.addUeToServer());
            }

            const btnDeleteEntity = document.getElementById("btn-delete-entity");
            if (btnDeleteEntity) {
                btnDeleteEntity.addEventListener("click", () => this.deleteSelectedEntityFromServer());
            }

            const btnRfScan = document.getElementById("btn-rf-scan");
            if (btnRfScan) {
                btnRfScan.addEventListener("click", () => this.runRfScanForActiveUe());
            }

            const btnNsaScg = document.getElementById("btn-nsa-scg");
            if (btnNsaScg) {
                btnNsaScg.addEventListener("click", () => this.toggleNsaScgOnServer());
            }

            const selectUeMode = document.getElementById("select-ue-mode");
            if (selectUeMode) {
                selectUeMode.addEventListener("change", (e) => this.changeActiveUeModeOnServer(e.target.value));
            }

        }



        updateClockStatus(statusText) {

            const badge = document.getElementById("clock-status-badge");

            if (badge) badge.textContent = `Đồng hồ: ${statusText}`;

        }



        setActiveUe(ueId) {

            this.activeUeId = ueId || null;

            if (ueId) {

                this.selectedEntity = { type: "ue", id: ueId };

            }

            const selectUe = document.getElementById("select-active-ue");

            if (selectUe && selectUe.value !== ueId) {

                selectUe.value = ueId || "";

            }

            this.updateNsaControls();

            this.updateEntityInspector();

            this.requestRender();

        }



        updateUeSelectDropdown() {

            const select = document.getElementById("select-active-ue");

            if (!select) return;

            const currentVal = select.value;

            select.innerHTML = '<option value="">-- Chọn UE để điều khiển --</option>';

            Object.values(this.ues).forEach(ue => {

                const opt = document.createElement("option");

                opt.value = ue.id;

                opt.textContent = `${ue.id} (${ue.supi || ''})`;

                select.appendChild(opt);

            });

            if (this.ues[currentVal]) {

                select.value = currentVal;

            } else if (Object.keys(this.ues).length > 0 && !this.activeUeId) {

                const firstId = Object.keys(this.ues)[0];

                select.value = firstId;

                this.setActiveUe(firstId);

            }

        }



        updateEntityInspector() {

            const container = document.getElementById("entity-details");

            if (!container) return;



            if (!this.selectedEntity) {

                container.innerHTML = '<p class="placeholder-text">Nhấp chuột vào trạm phát (gNB/eNB) hoặc thuê bao (UE) trên bản đồ để xem chi tiết hoặc kéo thả để di chuyển vị trí.</p>';

                return;

            }



            if (this.selectedEntity.type === "cell") {

                const cell = this.cells[this.selectedEntity.id];

                if (!cell) return;

                container.innerHTML = `

                    <div class="entity-card">

                        <h4>Trạm phát vô tuyến: ${escapeHtml(cell.id)}</h4>

                        <div class="entity-prop"><span class="prop-name">Loại trạm:</span><span class="prop-val">${escapeHtml((cell.cell_type || 'gnb').toUpperCase())}</span></div>

                        <div class="entity-prop"><span class="prop-name">PCI:</span><span class="prop-val">${cell.pci}</span></div>

                        <div class="entity-prop"><span class="prop-name">Băng tần:</span><span class="prop-val">${escapeHtml(cell.band)} (${cell.fc_ghz} GHz)</span></div>

                        <div class="entity-prop"><span class="prop-name">Tọa độ (X, Y):</span><span class="prop-val">(${cell.pos[0]}, ${cell.pos[1]}) m</span></div>

                        <div class="entity-prop"><span class="prop-name">Công suất phát (Ptx):</span><span class="prop-val">${cell.tx_power_dbm} dBm</span></div>

                    </div>

                `;

            } else if (this.selectedEntity.type === "ue") {

                const ue = this.ues[this.selectedEntity.id];

                if (!ue) return;

                const wpCount = ue.waypoints ? ue.waypoints.length : 0;

                container.innerHTML = `

                    ${this.noticeMessage ? `<div class="scan-alert">${escapeHtml(this.noticeMessage)}</div>` : ""}
                    <div class="entity-card">

                        <h4>Thiết bị thuê bao: ${escapeHtml(ue.id)}</h4>

                        <div class="entity-prop"><span class="prop-name">Chế độ mạng:</span><span class="prop-val">${escapeHtml(LIVE_MODE_LABELS[ue.mode || 'sa'] || '5G SA')}</span></div>
                        <div class="entity-prop"><span class="prop-name">SUPI:</span><span class="prop-val">${escapeHtml(ue.supi || '-')}</span></div>

                        <div class="entity-prop"><span class="prop-name">Tọa độ (X, Y):</span><span class="prop-val">(${ue.pos[0]}, ${ue.pos[1]}) m</span></div>

                        <div class="entity-prop"><span class="prop-name">RSRP đo được:</span><span class="prop-val">${ue.rsrp_dbm ? ue.rsrp_dbm.toFixed(1) : '-'} dBm</span></div>

                        <div class="entity-prop"><span class="prop-name">${ue.mode === 'nsa' ? 'Master 4G Anchor:' : 'Trạm phục vụ (Serving):'}</span><span class="prop-val">PCI ${ue.serving_cell !== null && ue.serving_cell !== undefined ? ue.serving_cell : '-'}</span></div>
                        ${ue.mode === 'nsa' ? `<div class="entity-prop"><span class="prop-name">5G SCG (NSA):</span><span class="prop-val">${ue.secondary_cell !== null && ue.secondary_cell !== undefined ? 'PCI ' + ue.secondary_cell : 'Chưa gắn (chỉ 4G MN)'}</span></div>` : ''}
                        ${ue.ssb_beam_idx !== null && ue.ssb_beam_idx !== undefined ? `<div class="entity-prop"><span class="prop-name">5G SSB Beam:</span><span class="prop-val">SSB #${ue.ssb_beam_idx} (8 chùm tia)</span></div>` : ''}

                        <div class="entity-prop"><span class="prop-name">Trạng thái RRC:</span><span class="prop-val">${escapeHtml(ue.state || 'RRC_IDLE')}</span></div>

                        <div class="entity-prop"><span class="prop-name">Trạng thái 5GMM:</span><span class="prop-val">${escapeHtml(ue.fgmm_state || '5GMM-DEREGISTERED')}</span></div>

                        <div class="entity-prop"><span class="prop-name">Vận tốc (Vx, Vy):</span><span class="prop-val">(${ue.velocity ? ue.velocity[0] : 0}, ${ue.velocity ? ue.velocity[1] : 0}) m/s</span></div>

                        <div class="entity-prop"><span class="prop-name">Waypoints:</span><span class="prop-val">${wpCount} điểm</span></div>

                    </div>
                    ${this.renderScanReportHtml(this.scanReportsByUe[ue.id])}

                `;

            }

        }



        updateUePositionToServer(ueId, x, y) {

            if (ws && ws.readyState === WebSocket.OPEN) {

                ws.send(JSON.stringify({

                    action: "update_ue_position",

                    ue_id: ueId,

                    pos: [x, y]

                }));

            } else {

                fetch(`/api/world/ues/${ueId}/position`, {

                    method: "POST",

                    headers: { "Content-Type": "application/json" },

                    body: JSON.stringify({ pos: [x, y] })

                }).catch(err => console.error(err));

            }

        }



        updateCellPositionToServer(cellId, x, y) {

            fetch(`/api/world/cells/${cellId}`, {

                method: "PUT",

                headers: { "Content-Type": "application/json" },

                body: JSON.stringify({ pos: [x, y] })

            }).catch(err => console.error(err));

        }



        updateUeMotionToServer(ueId, velocity, waypoints) {

            if (ws && ws.readyState === WebSocket.OPEN) {

                ws.send(JSON.stringify({

                    action: "set_ue_velocity",

                    ue_id: ueId,

                    velocity: velocity,

                    waypoints: waypoints

                }));

            }

            fetch(`/api/world/ues/${ueId}/motion`, {

                method: "PUT",

                headers: { "Content-Type": "application/json" },

                body: JSON.stringify({ velocity: velocity, waypoints: waypoints })

            }).catch(err => console.error(err));

        }



        fetchMdtLogs() {

            fetch("/api/world/mdt_logs")

                .then(r => r.json())

                .then(data => {

                    if (Array.isArray(data.mdt_logs)) {

                        this.mdtLogs = data.mdt_logs;

                        this.requestRender();

                    }

                })

                .catch(err => console.error("Failed to fetch MDT logs:", err));

        }



        calcRsrpUma(distM, ptxDbm, fcGhz) {
            const d3d = Math.max(10.0, Math.hypot(distM, 23.5));
            const pl = 28.0 + 22.0 * Math.log10(d3d) + 20.0 * Math.log10(fcGhz);
            return ptxDbm - pl - 22.0;
        }

        computeSsbBeams(cell, uePos, baseRsrp) {
            const dx = uePos[0] - cell.pos[0];
            const dy = uePos[1] - cell.pos[1];
            const angleDeg = (Math.abs(dx) < 1e-6 && Math.abs(dy) < 1e-6)
                ? 22.5
                : ((Math.atan2(dy, dx) * 180 / Math.PI) + 360) % 360;
            const beams = [];
            for (let k = 0; k < 8; k++) {
                const center = k * 45.0 + 22.5;
                let diff = Math.abs(angleDeg - center);
                if (diff > 180) diff = 360 - diff;
                let gain = diff <= 22.5 ? (3.0 - (diff / 22.5) * 2.5) : (diff <= 67.5 ? (-4.5 - ((diff - 22.5) / 45.0) * 5.5) : -14.0);
                beams.push({ idx: k, rsrp: baseRsrp + gain });
            }
            const sorted = beams.slice().sort((a, b) => b.rsrp - a.rsrp);
            return { angleDeg, bestIdx: sorted[0].idx, bestRsrp: sorted[0].rsrp, topBeams: sorted.slice(0, 3) };
        }

        renderScanReportHtml(scan) {
            if (!scan || !scan.ranked || !scan.ranked.length) return "";
            const b = scan.strongest;
            const rows = scan.ranked.map((r) => {
                const isBest = b && r.cell.id === b.cell.id;
                const cls = isBest ? "scan-row-best" : (r.status === "ignored" ? "scan-row-ignored" : "");
                const mark = isBest ? "★ " : (r.status === "ignored" ? "× " : "");
                return `
                    <tr class="${cls}">
                        <td>${mark}${escapeHtml(r.cell.id.toUpperCase())}</td>
                        <td>${escapeHtml((r.cell.band || "").toUpperCase())}</td>
                        <td>${r.dist.toFixed(0)}m</td>
                        <td>${r.rsrp.toFixed(1)}</td>
                    </tr>`;
            }).join("");
            const alertHtml = scan.fallbackReason ? `<div class="scan-alert">${escapeHtml(scan.fallbackReason)}</div>` : "";
            let steps = "";
            if (b) {
                if (b.isGnb) {
                    const topTxt = b.ssb.topBeams.map(bm => `SSB#${bm.idx}(${bm.rsrp.toFixed(1)})`).join(", ");
                    steps = `
                        <ol class="scan-steps">
                            <li><strong>RF Scan (5G SA):</strong> Chọn <code>${escapeHtml(b.cell.id.toUpperCase())}</code> (${escapeHtml((b.cell.band || "").toUpperCase())}, ${b.cell.fc_ghz} GHz)</li>
                            <li><strong>Bắt sóng Beam SSB:</strong> Quét <code>SSB #0..#7</code> &rarr; khóa <code>Best SSB #${b.ssb.bestIdx}</code> [${escapeHtml(topTxt)}]</li>
                            <li><strong>PSS/SSS &rarr; PCI:</strong> <code>N_ID(1)=${b.nid1}</code>, <code>N_ID(2)=${b.nid2}</code> &rarr; <code>PCI = 3×${b.nid1} + ${b.nid2} = ${b.derivedPci}</code></li>
                            <li><strong>PBCH MIB &amp; SIB1:</strong> <code>Srxlev = ${b.srxlev.toFixed(1)} dB</code> &gt; 0 &rarr; RACH khớp RO của SSB #${b.ssb.bestIdx}</li>
                        </ol>`;
                } else {
                    steps = `
                        <ol class="scan-steps">
                            <li><strong>RF Scan (4G LTE):</strong> Chọn <code>${escapeHtml(b.cell.id.toUpperCase())}</code> (${escapeHtml((b.cell.band || "").toUpperCase())}, ${b.rsrp.toFixed(1)} dBm)</li>
                            <li><strong>LTE PSS/SSS &rarr; PCI:</strong> <code>N_ID(1)=${b.nid1}</code>, <code>N_ID(2)=${b.nid2}</code> &rarr; <code>PCI = 3×${b.nid1} + ${b.nid2} = ${b.derivedPci}</code></li>
                            <li><strong>PBCH MIB &amp; SIB1/SIB2:</strong> <code>Srxlev = ${b.srxlev.toFixed(1)} dB</code> &gt; 0</li>
                            <li><strong>${scan.mode === "nsa" ? "5G NSA Anchor:" : "4G LTE Only:"}</strong> ${scan.mode === "nsa" ? "Đã bám 4G eNB. Bấm '+ Gắn 5G SCG (NSA)' khi cần thêm 5G." : "Bỏ qua toàn bộ trạm 5G gNB gần đó."}</li>
                        </ol>`;
                }
            }
            return `
                <div class="scan-report" id="rf-scan-report">
                    <div class="scan-report-title">Quét tần số &amp; Đồng bộ L1 (${escapeHtml(scan.ueId)} · ${escapeHtml(LIVE_MODE_LABELS[scan.mode || "sa"])})</div>
                    ${alertHtml}
                    <table class="scan-table">
                        <thead><tr><th>Trạm</th><th>Band</th><th>Khoảng cách</th><th>RSRP (dBm)</th></tr></thead>
                        <tbody>${rows}</tbody>
                    </table>
                    ${steps}
                </div>`;
        }

        updateNsaControls() {
            const btn = document.getElementById("btn-nsa-scg");
            const modeSel = document.getElementById("select-ue-mode");
            const ue = this.activeUeId ? this.ues[this.activeUeId] : null;
            if (ue && modeSel && ue.mode) {
                modeSel.value = ue.mode;
            }
            if (!btn) return;
            if (!ue || ue.mode !== "nsa") {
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

        runRfScanForActiveUe() {
            const ueId = this.activeUeId || Object.keys(this.ues)[0];
            if (!ueId || !this.ues[ueId]) return;
            const ue = this.ues[ueId];
            const mode = ue.mode || "sa";
            const cellList = Object.values(this.cells);
            const ranked = cellList.map(c => {
                const dist = Math.hypot(ue.pos[0] - c.pos[0], ue.pos[1] - c.pos[1]);
                const baseRsrp = this.calcRsrpUma(dist, c.tx_power_dbm || 46.0, c.fc_ghz || 2.55);
                const isGnb = (c.cell_type || "gnb").toLowerCase() === "gnb";
                const ssb = isGnb ? this.computeSsbBeams(c, ue.pos, baseRsrp) : null;
                const rsrp = isGnb ? ssb.bestRsrp : baseRsrp;
                const nid1 = Math.floor(c.pci / 3);
                const nid2 = c.pci % 3;
                const status = (mode === "lte_only" && isGnb) ? "ignored" : ((mode === "nsa" && isGnb) ? "scg_candidate" : "eligible");
                return { cell: c, isGnb, dist, rsrp, ssb, nid1, nid2, derivedPci: 3 * nid1 + nid2, srxlev: rsrp + 120.0, status };
            }).sort((a, b) => b.rsrp - a.rsrp);

            const gnbs = ranked.filter(r => r.isGnb);
            const enbs = ranked.filter(r => !r.isGnb);
            let strongest = null;
            let fallbackReason = null;
            if (mode === "lte_only") {
                strongest = enbs[0] || null;
                if (!strongest) fallbackReason = "UE 4G LTE Only không thấy trạm 4G eNB nào (bỏ qua trạm 5G gNB).";
            } else if (mode === "nsa") {
                strongest = enbs[0] || null;
                if (!strongest) fallbackReason = "5G NSA yêu cầu UE phải bắt vào 4G eNB Anchor trước; hãy thêm trạm 4G eNB.";
            } else {
                if (gnbs.length && gnbs[0].srxlev > 0) strongest = gnbs[0];
                else if (enbs.length) { strongest = enbs[0]; fallbackReason = "Không có 5G gNB đạt ngưỡng -> Fallback xuống 4G LTE eNB."; }
                else strongest = gnbs[0] || null;
            }
            this.scanReportsByUe[ue.id] = { ueId: ue.id, mode, ranked, strongest, fallbackReason };
            this.selectedEntity = { type: "ue", id: ue.id };
            this.updateNsaControls();
            this.updateEntityInspector();
            this.requestRender();
        }

        changeActiveUeModeOnServer(nextMode) {
            const ueId = this.activeUeId;
            if (!ueId || !this.ues[ueId]) return;
            this.noticeMessage = "";
            fetch(`/api/world/ues/${encodeURIComponent(ueId)}/mode`, {
                method: "PUT",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ mode: nextMode })
            })
                .then(r => r.json().then(d => ({ ok: r.ok, data: d })))
                .then(res => {
                    if (res.ok && res.data && res.data.id) {
                        this.ues[res.data.id] = res.data;
                        this.runRfScanForActiveUe();
                    } else if (res.data && res.data.error) {
                        this.noticeMessage = res.data.error;
                        this.updateEntityInspector();
                    }
                })
                .catch(err => console.error("Failed to change UE mode:", err));
        }

        toggleNsaScgOnServer() {
            const ueId = this.activeUeId;
            if (!ueId || !this.ues[ueId]) return;
            const ue = this.ues[ueId];
            this.noticeMessage = "";
            const wantAdd = !(ue.secondary_cell !== null && ue.secondary_cell !== undefined);
            fetch(`/api/world/ues/${encodeURIComponent(ueId)}/mode`, {
                method: "PUT",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ add_scg: wantAdd })
            })
                .then(r => r.json().then(d => ({ ok: r.ok, data: d })))
                .then(res => {
                    if (res.ok && res.data && res.data.id) {
                        this.ues[res.data.id] = res.data;
                        this.runRfScanForActiveUe();
                    } else if (res.data && res.data.error) {
                        this.noticeMessage = res.data.error;
                        this.selectedEntity = { type: "ue", id: ueId };
                        this.updateEntityInspector();
                    }
                })
                .catch(err => console.error("Failed to toggle NSA SCG:", err));
        }

        addViettelCellToServer() {
            const bandSel = document.getElementById("select-cell-band");
            const bandKey = bandSel ? bandSel.value : "n41";
            const preset = VIETTEL_BAND_PRESETS[bandKey] || VIETTEL_BAND_PRESETS.n41;
            const prefix = preset.cell_type === "enb" ? "enb" : "gnb";
            let idx = 1;
            while (this.cells[`${prefix}${idx}`]) idx++;
            const cellId = `${prefix}${idx}`;
            const usedPcis = new Set(Object.values(this.cells).map(c => c.pci));
            let pci = preset.cell_type === "enb" ? 101 : 1;
            while (usedPcis.has(pci)) pci++;

            const slot = Object.keys(this.cells).length;
            const angle = slot * 1.15 + 0.4;
            const radius = 160 + Math.floor(slot / 5) * 120;
            const nx = Math.round(this.panX + Math.cos(angle) * radius);
            const ny = Math.round(this.panY + Math.sin(angle) * radius);

            fetch("/api/world/cells", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    id: cellId,
                    pci: pci,
                    band: preset.band,
                    pos: [nx, ny],
                    tx_power_dbm: preset.tx_power_dbm,
                    cell_type: preset.cell_type
                })
            })
                .then(r => r.json().then(d => ({ ok: r.ok, data: d })))
                .then(res => {
                    if (res.ok && res.data && res.data.id) {
                        this.cells[res.data.id] = res.data;
                        this.selectedEntity = { type: "cell", id: res.data.id };
                        this.noticeMessage = "";
                        this.updateEntityInspector();
                        this.requestRender();
                    }
                })
                .catch(err => console.error("Failed to add cell:", err));
        }

        addUeToServer() {
            let idx = 1;
            while (this.ues[`ue${idx}`]) idx++;
            const ueId = `ue${idx}`;
            const usedSupis = new Set(Object.values(this.ues).map(u => u.supi));
            let supi = VALID_LIVE_SUPIS.find(s => !usedSupis.has(s));
            if (!supi) supi = VALID_LIVE_SUPIS[(idx - 1) % VALID_LIVE_SUPIS.length];
            const modeSel = document.getElementById("select-ue-mode");
            const mode = modeSel ? modeSel.value : "sa";

            const slot = Object.keys(this.ues).length;
            const angle = slot * 1.35 + 0.8;
            const radius = 75 + Math.floor(slot / 4) * 60;
            const nx = Math.round(this.panX + Math.cos(angle) * radius);
            const ny = Math.round(this.panY + Math.sin(angle) * radius);

            fetch("/api/world/ues", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ id: ueId, supi: supi, pos: [nx, ny], mode: mode })
            })
                .then(r => r.json().then(d => ({ ok: r.ok, data: d })))
                .then(res => {
                    if (res.ok && res.data && res.data.id) {
                        this.ues[res.data.id] = res.data;
                        this.noticeMessage = "";
                        this.setActiveUe(res.data.id);
                        this.updateUeSelectDropdown();
                        this.runRfScanForActiveUe();
                    }
                })
                .catch(err => console.error("Failed to add UE:", err));
        }

        deleteSelectedEntityFromServer() {
            if (!this.selectedEntity) return;
            const { type, id } = this.selectedEntity;
            const url = type === "cell" ? `/api/world/cells/${encodeURIComponent(id)}` : `/api/world/ues/${encodeURIComponent(id)}`;
            fetch(url, { method: "DELETE" })
                .then(r => {
                    if (!r.ok) return;
                    if (type === "cell") {
                        delete this.cells[id];
                    } else {
                        delete this.ues[id];
                        delete this.scanReportsByUe[id];
                        if (this.activeUeId === id) {
                            const rem = Object.keys(this.ues);
                            this.activeUeId = rem.length ? rem[0] : null;
                        }
                        this.updateUeSelectDropdown();
                    }
                    this.selectedEntity = this.activeUeId
                        ? { type: "ue", id: this.activeUeId }
                        : (Object.keys(this.cells).length ? { type: "cell", id: Object.keys(this.cells)[0] } : null);
                    this.updateEntityInspector();
                    this.requestRender();
                })
                .catch(err => console.error("Failed to delete entity:", err));
        }

        fetchHeatmapGrid() {

            const [minX, maxY] = this.screenToWorld(0, 0);

            const [maxX, minY] = this.screenToWorld(this.viewWidth, this.viewHeight);

            const query = `min_x=${Math.floor(minX)}&max_x=${Math.ceil(maxX)}&min_y=${Math.floor(minY)}&max_y=${Math.ceil(maxY)}&step_m=50`;

            fetch(`/api/world/rsrp_map?${query}`)

                .then(r => r.json())

                .then(data => {

                    this.heatmapData = data;

                    this.requestRender();

                })

                .catch(err => console.error("Failed to fetch RSRP map:", err));

        }

    }



    // -------------------------------------------------------------------------

    // SEQUENCE DIAGRAM LOGIC (Preserved from T0.3b)

    // -------------------------------------------------------------------------

    const IFACE_COLORS = {

        "uu": "#800080",

        "n2": "#0066CC",

        "sbi": "#2E8B57",

        "namf": "#2E8B57",

        "nsmf": "#2E8B57",

        "npcf": "#2E8B57",

        "nudm": "#2E8B57",

        "n3": "#FF8C00",

        "n4": "#FF8C00",

        "s6a": "#0066CC",

        "s11": "#FF8C00",

        "s1-u": "#FF8C00",

        "s1-mme": "#0066CC"

    };



    function getIfaceColor(iface) {

        if (!iface) return "#333333";

        const norm = iface.trim().toLowerCase();

        for (const [prefix, color] of Object.entries(IFACE_COLORS)) {

            if (norm.startsWith(prefix)) return color;

        }

        return "#333333";

    }



    function normEntity(s) {

        if (!s) return "Air";

        s = s.trim();

        if (s.toLowerCase() === "broadcast" || s.toLowerCase() === "air") return "Air";

        if (s.includes("#")) {

            const base = s.split("#")[0];

            if (["gNB", "UE", "eNB"].includes(base)) return base;

        }

        return s;

    }



    function escapeHtml(str) {

        if (str === null || str === undefined) return "";

        return String(str)

            .replace(/&/g, "&amp;")

            .replace(/</g, "&lt;")

            .replace(/>/g, "&gt;")

            .replace(/"/g, "&quot;")

            .replace(/'/g, "&#039;");

    }



    function renderDiagram() {

        const svg = document.getElementById("sequence-svg");

        if (!svg) return;



        while (svg.firstChild) {

            svg.removeChild(svg.firstChild);

        }



        // Collect unique entities

        const entities = [];

        events.forEach(ev => {

            const s = normEntity(ev.src);

            const d = normEntity(ev.dst);

            [s, d].forEach(ent => {

                if (ent && !entities.includes(ent)) {

                    entities.push(ent);

                }

            });

        });



        if (entities.length === 0) {

            ["UE", "gNB", "AMF", "SMF", "UPF", "Air"].forEach(e => entities.push(e));

        }



        const width = Math.max(1000, entities.length * 160);

        const rowHeight = 45;

        const headerHeight = 70;

        const totalHeight = Math.max(700, headerHeight + events.length * rowHeight + 50);



        svg.setAttribute("width", width.toString());

        svg.setAttribute("height", totalHeight.toString());

        svg.setAttribute("viewBox", `0 0 ${width} ${totalHeight}`);



        const colWidth = width / (entities.length + 1);

        const entityX = {};

        entities.forEach((ent, idx) => {

            entityX[ent] = Math.round((idx + 1) * colWidth);

        });



        // Defs: markers

        const defs = document.createElementNS(SVG_NS, "defs");

        const dark = isDarkTheme();

        const colors = dark ? [

            ["purple", "#C084FC"],

            ["blue", "#38BDF8"],

            ["green", "#34D399"],

            ["orange", "#FB923C"],

            ["gray", "#94A3B8"]

        ] : [

            ["purple", "#7E22CE"],

            ["blue", "#0369A1"],

            ["green", "#047857"],

            ["orange", "#C2410C"],

            ["gray", "#475569"]

        ];

        const colorMap = Object.fromEntries(colors);

        colors.forEach(([name, hex]) => {

            const marker = document.createElementNS(SVG_NS, "marker");

            marker.setAttribute("id", `arrow-${name}`);

            marker.setAttribute("viewBox", "0 0 10 10");

            marker.setAttribute("refX", "8");

            marker.setAttribute("refY", "5");

            marker.setAttribute("markerWidth", "6");

            marker.setAttribute("markerHeight", "6");

            marker.setAttribute("orient", "auto-start-reverse");

            const path = document.createElementNS(SVG_NS, "path");

            path.setAttribute("d", "M 0 1 L 10 5 L 0 9 z");

            path.setAttribute("fill", hex);

            marker.appendChild(path);

            defs.appendChild(marker);

        });

        svg.appendChild(defs);



        // Header lifelines

        entities.forEach(ent => {

            const x = entityX[ent];

            const box = document.createElementNS(SVG_NS, "rect");

            box.setAttribute("x", (x - 46).toString());

            box.setAttribute("y", "14");

            box.setAttribute("width", "92");

            box.setAttribute("height", "28");

            box.setAttribute("rx", "4");

            box.setAttribute("fill", dark ? "#17202C" : "#FFFFFF");

            box.setAttribute("stroke", dark ? "#32455D" : "#CBD5E1");

            box.setAttribute("stroke-width", "1");

            svg.appendChild(box);



            const text = document.createElementNS(SVG_NS, "text");

            text.setAttribute("x", x.toString());

            text.setAttribute("y", "32");

            text.setAttribute("text-anchor", "middle");

            text.setAttribute("font-size", "13");

            text.setAttribute("font-weight", "600");

            text.setAttribute("font-family", "Consolas, monospace");

            text.setAttribute("fill", dark ? "#E6EDF5" : "#0F172A");

            text.textContent = ent;

            svg.appendChild(text);



            const line = document.createElementNS(SVG_NS, "line");

            line.setAttribute("x1", x.toString());

            line.setAttribute("y1", "44");

            line.setAttribute("x2", x.toString());

            line.setAttribute("y2", (totalHeight - 20).toString());

            line.setAttribute("stroke", dark ? "#2D4057" : "#CBD5E1");

            line.setAttribute("stroke-width", "1.2");

            line.setAttribute("stroke-dasharray", "4,4");

            svg.appendChild(line);

        });



        // Render rows

        let currY = headerHeight;

        events.forEach((ev, idx) => {

            const kind = ev.kind || "msg";

            const rowGroup = document.createElementNS(SVG_NS, "g");

            rowGroup.style.cursor = "pointer";

            rowGroup.addEventListener("click", () => updateInspector(ev));



            if (kind === "msg") {

                const src = normEntity(ev.src);

                const dst = normEntity(ev.dst);

                const x1 = entityX[src] || 50;

                const x2 = entityX[dst] || 50;

                const rawColor = getIfaceColor(ev.interface || ev.iface);

                let markerName = "gray";

                if (rawColor === "#800080") markerName = "purple";

                else if (rawColor === "#0066CC") markerName = "blue";

                else if (rawColor === "#2E8B57") markerName = "green";

                else if (rawColor === "#FF8C00") markerName = "orange";

                const ifaceColor = colorMap[markerName] || rawColor;



                const line = document.createElementNS(SVG_NS, "line");

                line.setAttribute("x1", x1.toString());

                line.setAttribute("y1", currY.toString());

                line.setAttribute("x2", x2.toString());

                line.setAttribute("y2", currY.toString());

                line.setAttribute("stroke", ifaceColor);

                line.setAttribute("stroke-width", "1.8");

                line.setAttribute("marker-end", `url(#arrow-${markerName})`);

                rowGroup.appendChild(line);



                const label = document.createElementNS(SVG_NS, "text");

                const midX = (x1 + x2) / 2;

                label.setAttribute("x", midX.toString());

                label.setAttribute("y", (currY - 7).toString());

                label.setAttribute("text-anchor", "middle");

                label.setAttribute("font-size", "12");

                label.setAttribute("font-weight", "600");

                label.setAttribute("font-family", "Consolas, monospace");

                label.setAttribute("fill", ifaceColor);

                label.textContent = ev.name || "Msg";

                rowGroup.appendChild(label);

            } else if (kind === "calc") {

                const src = normEntity(ev.src);

                const x = entityX[src] || 50;

                const rect = document.createElementNS(SVG_NS, "rect");

                rect.setAttribute("x", (x - 80).toString());

                rect.setAttribute("y", (currY - 12).toString());

                rect.setAttribute("width", "160");

                rect.setAttribute("height", "24");

                rect.setAttribute("fill", "#FFF9E6");

                rect.setAttribute("stroke", "#D4A017");

                rect.setAttribute("stroke-width", "1");

                rect.setAttribute("rx", "3");

                rowGroup.appendChild(rect);



                const text = document.createElementNS(SVG_NS, "text");

                text.setAttribute("x", x.toString());

                text.setAttribute("y", (currY + 4).toString());

                text.setAttribute("text-anchor", "middle");

                text.setAttribute("font-size", "12");

                text.setAttribute("fill", "#7A5200");

                text.textContent = `[Calc] ${ev.name || ''}`;

                rowGroup.appendChild(text);

            } else if (kind === "state") {

                const src = normEntity(ev.src);

                const x = entityX[src] || 50;

                const rect = document.createElementNS(SVG_NS, "rect");

                rect.setAttribute("x", (x - 80).toString());

                rect.setAttribute("y", (currY - 12).toString());

                rect.setAttribute("width", "160");

                rect.setAttribute("height", "24");

                rect.setAttribute("fill", "#E6F3FF");

                rect.setAttribute("stroke", "#0066CC");

                rect.setAttribute("stroke-width", "1");

                rect.setAttribute("rx", "3");

                rowGroup.appendChild(rect);



                const text = document.createElementNS(SVG_NS, "text");

                text.setAttribute("x", x.toString());

                text.setAttribute("y", (currY + 4).toString());

                text.setAttribute("text-anchor", "middle");

                text.setAttribute("font-size", "12");

                text.setAttribute("fill", "#004C99");

                text.textContent = `State: ${ev.state || ''}`;

                rowGroup.appendChild(text);

            }



            svg.appendChild(rowGroup);

            currY += rowHeight;

        });

    }



    function updateInspector(ev) {

        if (!ev) return;

        const msgName = document.getElementById("msg-name");

        const msgIface = document.getElementById("msg-iface");

        const msgProto = document.getElementById("msg-proto");

        const msgExpl = document.getElementById("msg-explanation");

        const msgTree = document.getElementById("msg-decode-tree");

        const msgHex = document.getElementById("msg-raw-hex");



        if (msgName) msgName.textContent = ev.name || "-";

        if (msgIface) msgIface.textContent = ev.interface || ev.iface || "-";

        if (msgProto) msgProto.textContent = ev.protocol || ev.proto || "-";

        if (msgExpl) msgExpl.textContent = ev.explanation_vi || ev.explanation || ev.desc || "-";



        if (msgTree) {

            if (ev.decode_tree) {

                msgTree.textContent = typeof ev.decode_tree === "string" ? ev.decode_tree : JSON.stringify(ev.decode_tree, null, 2);

            } else {

                msgTree.textContent = "-";

            }

        }



        if (msgHex) {

            msgHex.textContent = ev.raw_hex || "-";

        }

    }



    // -------------------------------------------------------------------------

    // WEBSOCKET COMMUNICATION

    // -------------------------------------------------------------------------

    function initWebSocket() {

        const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";

        const wsUrl = `${protocol}//${window.location.host}/ws`;

        ws = new WebSocket(wsUrl);



        const statusBadge = document.getElementById("connection-status");



        ws.onopen = function() {

            if (statusBadge) {

                const stTxt = statusBadge.querySelector(".status-text");

                if (stTxt) stTxt.textContent = "Đã kết nối";

                else statusBadge.textContent = "Đã kết nối";

                statusBadge.classList.remove("status-connecting", "status-disconnected");

                statusBadge.classList.add("status-connected");

            }

            // Request simulation world state upon connect

            ws.send(JSON.stringify({ action: "get_world" }));

        };



        ws.onmessage = function(event) {

            try {

                const data = JSON.parse(event.data);

                if (data.type === "world") {

                    if (data.world && window.simMap) {

                        const w = data.world;

                        if (w.cells) {

                            window.simMap.cells = {};

                            w.cells.forEach(c => window.simMap.cells[c.id] = c);

                        }

                        if (w.ues) {

                            window.simMap.ues = {};

                            w.ues.forEach(u => window.simMap.ues[u.id] = u);

                            window.simMap.updateUeSelectDropdown();

                        }

                        if (Array.isArray(data.mdt_logs)) {

                            window.simMap.mdtLogs = data.mdt_logs;

                        } else if (Array.isArray(w.mdt_logs)) {

                            window.simMap.mdtLogs = w.mdt_logs;

                        }

                        window.simMap.requestRender();

                    }

                } else if (data.type === "mdt_record") {

                    if (data.mdt_record && window.simMap) {

                        window.simMap.mdtLogs.push(data.mdt_record);

                        window.simMap.requestRender();

                    }

                } else if (data.type === "ue_moved" || data.type === "ue_motion_updated") {

                    if (data.ue && window.simMap) {

                        window.simMap.ues[data.ue.id] = data.ue;

                        if (window.simMap.selectedEntity && window.simMap.selectedEntity.id === data.ue.id) {

                            window.simMap.updateEntityInspector();

                        }

                        window.simMap.requestRender();

                    }

                } else if (data.type === "ue_added") {

                    if (data.ue && window.simMap) {

                        window.simMap.ues[data.ue.id] = data.ue;

                        window.simMap.updateUeSelectDropdown();

                        window.simMap.requestRender();

                    }

                } else if (data.type === "ue_deleted") {

                    if (data.ue_id && window.simMap) {

                        delete window.simMap.ues[data.ue_id];

                        window.simMap.updateUeSelectDropdown();

                        window.simMap.requestRender();

                    }

                } else if (data.type === "cell_added" || data.type === "cell_updated") {

                    if (data.cell && window.simMap) {

                        window.simMap.cells[data.cell.id] = data.cell;

                        window.simMap.requestRender();

                    }

                } else if (data.type === "cell_deleted") {

                    if (data.cell_id && window.simMap) {

                        delete window.simMap.cells[data.cell_id];

                        window.simMap.requestRender();

                    }

                } else if (data.type === "events") {

                    if (Array.isArray(data.events)) {

                        events = data.events;

                        if (currentTab === "sequence") renderDiagram();

                    }

                } else if (data.kind || data.name) {

                    events.push(data);

                    if (currentTab === "sequence") renderDiagram();

                    updateInspector(data);

                }

            } catch (e) {

                console.error("WS message parse error:", e);

            }

        };



        ws.onclose = function() {

            if (statusBadge) {

                const stTxt = statusBadge.querySelector(".status-text");

                if (stTxt) stTxt.textContent = "Mất kết nối";

                else statusBadge.textContent = "Mất kết nối";

                statusBadge.classList.remove("status-connecting", "status-connected");

                statusBadge.classList.add("status-disconnected");

            }

            setTimeout(initWebSocket, 2000);

        };



        ws.onerror = function(err) {

            console.error("WS error:", err);

            ws.close();

        };

    }



    // -------------------------------------------------------------------------

    // PROCEDURE INSPECTOR (Task T9.3)

    // -------------------------------------------------------------------------

    class ProcedureInspector {

        constructor() {

            this.procedures = [];

            this.activeProc = null;

            this.activeMsg = null;

            this.currentSubtab = "decode";

            this.initListeners();

        }



        initListeners() {

            const btnDecode = document.getElementById("btn-subtab-decode");

            const btnExpl = document.getElementById("btn-subtab-expl");

            const btnHex = document.getElementById("btn-subtab-hex");



            if (btnDecode) btnDecode.addEventListener("click", () => this.switchSubtab("decode"));

            if (btnExpl) btnExpl.addEventListener("click", () => this.switchSubtab("expl"));

            if (btnHex) btnHex.addEventListener("click", () => this.switchSubtab("hex"));



            const selectProcUe = document.getElementById("select-proc-ue");

            if (selectProcUe) {

                selectProcUe.addEventListener("change", (e) => {

                    this.fetchProcedures(e.target.value);

                });

            }



            const btnExportSvg = document.getElementById("btn-export-proc-svg");

            if (btnExportSvg) {

                btnExportSvg.addEventListener("click", () => {

                    if (this.activeProc) {

                        window.open(`/api/procedures/${this.activeProc.id}/svg`, "_blank");

                    }

                });

            }



            const btnExportPng = document.getElementById("btn-export-proc-png");

            if (btnExportPng) {

                btnExportPng.addEventListener("click", () => {

                    if (this.activeProc) {

                        window.open(`/api/procedures/${this.activeProc.id}/png`, "_blank");

                    }

                });

            }

        }



        switchSubtab(subtab) {

            this.currentSubtab = subtab;

            ["decode", "expl", "hex"].forEach(name => {

                const btn = document.getElementById(`btn-subtab-${name}`);

                const view = document.getElementById(`proc-subview-${name}`);

                if (btn) btn.classList.toggle("active", name === subtab);

                if (view) view.classList.toggle("active", name === subtab);

            });

        }



        fetchProcedures(ueId = null) {

            let url = "/api/procedures";

            if (ueId) url += `?ue_id=${encodeURIComponent(ueId)}`;

            fetch(url)

                .then(r => r.json())

                .then(list => {

                    this.procedures = list;

                    this.renderProcedureList();

                    if (list.length > 0 && !this.activeProc) {

                        this.selectProcedure(list[0].id);

                    }

                })

                .catch(err => console.error("Failed to fetch procedures:", err));

        }



        renderProcedureList() {

            const container = document.getElementById("procedure-list");

            const countBadge = document.getElementById("proc-count-badge");

            if (countBadge) countBadge.textContent = String((this.procedures || []).length);

            if (!container) return;

            if (!this.procedures || this.procedures.length === 0) {

                container.innerHTML = '<p class="placeholder-text">Chưa ghi nhận thủ tục nào.</p>';

                return;

            }



            container.innerHTML = "";

            this.procedures.forEach(proc => {

                const card = document.createElement("div");

                card.className = "proc-card" + (this.activeProc && this.activeProc.id === proc.id ? " active" : "");

                card.addEventListener("click", () => this.selectProcedure(proc.id));



                const isSuccess = (proc.status === "SUCCESS");

                const statusBadgeClass = isSuccess ? "proc-status-success" : "proc-status-progress";

                const statusLabel = isSuccess ? "Thành công" : "Đang thực hiện";



                card.innerHTML = `

                    <div class="proc-card-title">${escapeHtml(proc.name)}</div>

                    <div class="proc-card-meta">

                        <span>UE: ${escapeHtml(proc.ue_id || 'Tất cả')}</span>

                        <span class="proc-status-badge ${statusBadgeClass}">${statusLabel}</span>

                    </div>

                `;

                container.appendChild(card);

            });

        }



        selectProcedure(procId) {

            const proc = this.procedures.find(p => p.id === procId);

            if (!proc) return;

            this.activeProc = proc;

            this.renderProcedureList();



            const titleEl = document.getElementById("current-proc-title");

            if (titleEl) {

                titleEl.textContent = `Chi tiết Thủ tục: ${proc.name} (ID: ${proc.id})`;

            }



            const timeline = document.getElementById("proc-messages-timeline");

            if (!timeline) return;



            timeline.innerHTML = "";

            (proc.events || []).forEach((ev, idx) => {

                const item = document.createElement("div");

                item.className = "proc-msg-item" + (idx === 0 ? " active" : "");

                item.addEventListener("click", () => {

                    const allItems = timeline.querySelectorAll(".proc-msg-item");

                    allItems.forEach(el => el.classList.remove("active"));

                    item.classList.add("active");

                    this.inspectMessage(ev);

                });



                const ifaceColor = getIfaceColor(ev.interface);

                item.innerHTML = `

                    <span><b>${idx + 1}.</b> ${escapeHtml(ev.name || 'Msg')}</span>

                    <span class="badge" style="background-color: ${ifaceColor}; color: #FFFFFF;">${escapeHtml(ev.interface || '-')}</span>

                `;

                timeline.appendChild(item);

            });



            if (proc.events && proc.events.length > 0) {

                this.inspectMessage(proc.events[0]);

            }

        }



        inspectMessage(ev) {

            this.activeMsg = ev;

            const seq = ev.seq !== undefined ? ev.seq : (events.indexOf(ev) >= 0 ? events.indexOf(ev) : 0);



            fetch(`/api/events/${seq}/inspect`)

                .then(r => r.json())

                .then(data => {

                    const decodeEl = document.getElementById("proc-decode-tree-view");

                    const explEl = document.getElementById("proc-explanation-view");

                    const hexEl = document.getElementById("proc-hex-dump-view");



                    if (decodeEl) {

                        decodeEl.textContent = JSON.stringify(data.decode_tree || ev.decode_tree || {}, null, 2);

                    }

                    if (explEl) {

                        explEl.textContent = data.explanation_vi || ev.explanation || "Chưa có giải thích cho bản tin này.";

                    }

                    if (hexEl) {

                        hexEl.textContent = data.hex_dump || ev.raw_hex || "-";

                    }

                })

                .catch(() => {

                    const decodeEl = document.getElementById("proc-decode-tree-view");

                    const explEl = document.getElementById("proc-explanation-view");

                    const hexEl = document.getElementById("proc-hex-dump-view");

                    if (decodeEl) decodeEl.textContent = JSON.stringify(ev.decode_tree || {}, null, 2);

                    if (explEl) explEl.textContent = ev.explanation || "-";

                    if (hexEl) hexEl.textContent = ev.raw_hex || "-";

                });

        }

    }



    // -------------------------------------------------------------------------

    // INITIALIZATION

    // -------------------------------------------------------------------------

    document.addEventListener("DOMContentLoaded", function() {

        // Restore persisted theme (default: dark Precision RF Lab)

        try {

            const savedTheme = window.localStorage.getItem("emu5g-theme");

            if (savedTheme === "light" || savedTheme === "dark") {

                document.documentElement.setAttribute("data-theme", savedTheme);

            }

        } catch (e) {}



        const btnTheme = document.getElementById("btn-theme-toggle");

        if (btnTheme) {

            btnTheme.addEventListener("click", () => {

                applyTheme(isDarkTheme() ? "light" : "dark");

            });

        }



        // Tab listeners

        const btnTabMap = document.getElementById("tab-btn-map");

        if (btnTabMap) btnTabMap.addEventListener("click", () => switchTab("map"));



        const btnTabProc = document.getElementById("tab-btn-procedures");

        if (btnTabProc) btnTabProc.addEventListener("click", () => switchTab("procedures"));



        const btnTabSeq = document.getElementById("tab-btn-sequence");

        if (btnTabSeq) btnTabSeq.addEventListener("click", () => switchTab("sequence"));



        window.procInspector = new ProcedureInspector();



        // Global Step Button (Header)

        const btnStep = document.getElementById("btn-step");

        if (btnStep) {

            btnStep.addEventListener("click", function() {

                if (ws && ws.readyState === WebSocket.OPEN) {

                    ws.send(JSON.stringify({ action: "step" }));

                }

            });

        }



        // Initialize Simulation Map

        window.simMap = new SimulationMap("sim-map-canvas");



        // Fetch initial world via REST as well

        fetch("/api/world")

            .then(r => r.json())

            .then(w => {

                if (window.simMap && w) {

                    if (w.cells) {

                        window.simMap.cells = {};

                        w.cells.forEach(c => window.simMap.cells[c.id] = c);

                    }

                    if (w.ues) {

                        window.simMap.ues = {};

                        w.ues.forEach(u => window.simMap.ues[u.id] = u);

                        window.simMap.updateUeSelectDropdown();

                    }

                    window.simMap.requestRender();

                }

            })

            .catch(() => {});



        // Fetch initial events

        fetch("/api/events")

            .then(r => r.json())

            .then(data => {

                if (Array.isArray(data)) {

                    events = data;

                    if (currentTab === "sequence") renderDiagram();

                    if (events.length > 0) updateInspector(events[events.length - 1]);

                }

            })

            .catch(() => {});



        // Connect WebSocket

        initWebSocket();

    });



    window.switchTab = switchTab;

})();

