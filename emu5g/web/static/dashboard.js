// Emu5G Real-time Sequence Diagram Dashboard Client (Task T0.3b)
(function() {
    let ws = null;
    let events = [];
    const SVG_NS = "http://www.w3.org/2000/svg";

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
        const colors = [
            ["purple", "#800080"],
            ["blue", "#0066CC"],
            ["green", "#2E8B57"],
            ["orange", "#FF8C00"],
            ["gray", "#333333"]
        ];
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

        // Draw lifelines
        entities.forEach(ent => {
            const x = entityX[ent];

            // Header rect
            const rect = document.createElementNS(SVG_NS, "rect");
            rect.setAttribute("x", (x - 45).toString());
            rect.setAttribute("y", "15");
            rect.setAttribute("width", "90");
            rect.setAttribute("height", "30");
            rect.setAttribute("rx", "4");
            rect.setAttribute("fill", "#F4F4F4");
            rect.setAttribute("stroke", "#666666");
            rect.setAttribute("stroke-width", "1.2");
            svg.appendChild(rect);

            // Header text
            const title = document.createElementNS(SVG_NS, "text");
            title.setAttribute("x", x.toString());
            title.setAttribute("y", "35");
            title.setAttribute("class", "lifeline-title");
            title.textContent = ent;
            svg.appendChild(title);

            // Vertical line
            const vline = document.createElementNS(SVG_NS, "line");
            vline.setAttribute("x1", x.toString());
            vline.setAttribute("y1", "45");
            vline.setAttribute("x2", x.toString());
            vline.setAttribute("y2", (totalHeight - 20).toString());
            vline.setAttribute("class", "lifeline-bar");
            svg.appendChild(vline);
        });

        // Draw events
        let currY = headerHeight;
        events.forEach(ev => {
            const kind = ev.kind || "msg";
            const src = normEntity(ev.src);
            const dst = normEntity(ev.dst);
            const x1 = entityX[src] || colWidth;
            const x2 = entityX[dst] || (colWidth * 2);
            const color = getIfaceColor(ev.iface);

            let markerName = "gray";
            if (color === "#800080") markerName = "purple";
            else if (color === "#0066CC") markerName = "blue";
            else if (color === "#2E8B57") markerName = "green";
            else if (color === "#FF8C00") markerName = "orange";

            if (kind === "msg") {
                const group = document.createElementNS(SVG_NS, "g");
                group.setAttribute("class", "diagram-arrow-group");
                group.style.cursor = "pointer";

                const line = document.createElementNS(SVG_NS, "line");
                line.setAttribute("x1", x1.toString());
                line.setAttribute("y1", currY.toString());
                line.setAttribute("x2", x2.toString());
                line.setAttribute("y2", currY.toString());
                line.setAttribute("stroke", color);
                line.setAttribute("stroke-width", "2");
                line.setAttribute("marker-end", `url(#arrow-${markerName})`);
                group.appendChild(line);

                const label = document.createElementNS(SVG_NS, "text");
                label.setAttribute("x", Math.round((x1 + x2) / 2).toString());
                label.setAttribute("y", (currY - 6).toString());
                label.setAttribute("text-anchor", "middle");
                label.setAttribute("fill", color);
                label.setAttribute("class", "msg-label");
                label.textContent = ev.name || "Message";
                group.appendChild(label);

                // Click event on arrow to open inspector panel
                group.addEventListener("click", () => {
                    updateInspector(ev);
                });

                svg.appendChild(group);
            } else if (kind === "calc") {
                const box = document.createElementNS(SVG_NS, "rect");
                const bx = Math.max(10, Math.min(width - 210, x1 + 10));
                box.setAttribute("x", bx.toString());
                box.setAttribute("y", (currY - 10).toString());
                box.setAttribute("width", "200");
                box.setAttribute("height", "22");
                box.setAttribute("class", "calc-box");
                svg.appendChild(box);

                const txt = document.createElementNS(SVG_NS, "text");
                txt.setAttribute("x", (bx + 6).toString());
                txt.setAttribute("y", (currY + 5).toString());
                txt.setAttribute("fill", "#7A5200");
                txt.setAttribute("class", "msg-label");
                txt.textContent = `[Calc] ${ev.name || ""}`;
                svg.appendChild(txt);
            } else if (kind === "state") {
                const box = document.createElementNS(SVG_NS, "rect");
                const bx = Math.max(10, Math.min(width - 210, x1 - 100));
                box.setAttribute("x", bx.toString());
                box.setAttribute("y", (currY - 10).toString());
                box.setAttribute("width", "200");
                box.setAttribute("height", "22");
                box.setAttribute("class", "state-box");
                svg.appendChild(box);

                const txt = document.createElementNS(SVG_NS, "text");
                txt.setAttribute("x", (bx + 6).toString());
                txt.setAttribute("y", (currY + 5).toString());
                txt.setAttribute("fill", "#004C99");
                txt.setAttribute("class", "msg-label");
                txt.textContent = `State: ${typeof ev.state === "object" ? JSON.stringify(ev.state) : (ev.state || "")}`;
                svg.appendChild(txt);
            }

            currY += rowHeight;
        });
    }

    function connectWS() {
        const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
        const wsUrl = `${protocol}//${window.location.host}/ws`;
        const statusEl = document.getElementById("connection-status");

        ws = new WebSocket(wsUrl);

        ws.onopen = function() {
            if (statusEl) {
                statusEl.textContent = "Đã kết nối";
                statusEl.className = "badge connected";
            }
        };

        ws.onclose = function() {
            if (statusEl) {
                statusEl.textContent = "Mất kết nối";
                statusEl.className = "badge disconnected";
            }
            setTimeout(connectWS, 2000);
        };

        ws.onerror = function(err) {
            console.error("WebSocket error:", err);
        };

        ws.onmessage = function(e) {
            try {
                const data = JSON.parse(e.data);
                if (data.type === "event") {
                    addEventToDiagram(data.event);
                } else if (data.type === "events") {
                    data.events.forEach(ev => events.push(ev));
                    events.sort((a, b) => (a.seq || 0) - (b.seq || 0));
                    renderDiagram();
                    if (events.length > 0) {
                        updateInspector(events[events.length - 1]);
                    }
                }
            } catch (err) {
                console.error("Failed to parse WS message:", err);
            }
        };
    }

    function addEventToDiagram(ev) {
        events.push(ev);
        events.sort((a, b) => (a.seq || 0) - (b.seq || 0));
        renderDiagram();
        updateInspector(ev);
    }

    function updateInspector(ev) {
        document.getElementById("msg-name").textContent = ev.name || "-";
        document.getElementById("msg-iface").textContent = ev.iface || "-";
        document.getElementById("msg-proto").textContent = ev.proto || "-";
        document.getElementById("msg-explanation").textContent = ev.explanation || ev.giai_thich || "Không có giải thích";
        document.getElementById("msg-decode-tree").textContent = typeof ev.decode_tree === "object" ? JSON.stringify(ev.decode_tree, null, 2) : (ev.decode_tree || "-");
        document.getElementById("msg-raw-hex").textContent = ev.raw_hex || "-";
    }

    document.addEventListener("DOMContentLoaded", function() {
        connectWS();

        const btnStep = document.getElementById("btn-step");
        if (btnStep) {
            btnStep.addEventListener("click", function() {
                if (ws && ws.readyState === WebSocket.OPEN) {
                    ws.send(JSON.stringify({ action: "step" }));
                }
            });
        }
    });
})();
