// Emu5G Real-time Dashboard Client
(function() {
    let ws = null;
    let events = [];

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
                    data.events.forEach(addEventToDiagram);
                }
            } catch (err) {
                console.error("Failed to parse WS message:", err);
            }
        };
    }

    function addEventToDiagram(ev) {
        events.push(ev);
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
