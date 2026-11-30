"""Emu5G Simulation World Model and Spatial Manager (Task T9.1).

Manages base stations (gNB, eNB), user equipment (UE), motion trajectories,
RSRP calculation per 3GPP TR 38.901 UMa model, and positions synchronization
with AirProcess.
"""

import asyncio
import inspect
import logging
import math
import os
from pathlib import Path
import threading
from typing import Any, Callable, Dict, List, Optional, Tuple, Union
import yaml

from emu5g.radio.channel import compute_rsrp, FC_GHZ_N41, P_TX_DBM_DEFAULT

logger = logging.getLogger(__name__)

# Band to carrier frequency mapping in GHz (Viettel 5G/4G bands + compatibility entries)
BAND_FREQUENCIES: Dict[str, float] = {
    "n41": 2.55,
    "n28": 0.773,
    "b3": 1.835,
    "b1": 2.14,
    "b8": 0.945,
    "b28": 0.773,
    "lte": 1.835,
    "n78": 3.5,
}

# Defensive system boundaries per SPEC / TASKS
COORD_MIN_M = -50000.0
COORD_MAX_M = 50000.0
TX_POWER_MIN_DBM = 0.0
TX_POWER_MAX_DBM = 60.0
MAX_CELLS = 50
MAX_UES = 100


def get_band_frequency(band: str) -> float:
    """Return carrier frequency in GHz for given 3GPP band."""
    norm = band.strip().lower()
    return BAND_FREQUENCIES.get(norm, FC_GHZ_N41)


def load_valid_supis(subscribers_file: Optional[Union[str, Path]] = None) -> List[str]:
    """Load valid subscriber SUPIs from subscribers.yaml."""
    if subscribers_file is None:
        subscribers_file = Path(__file__).parent.parent.parent / "data" / "subscribers.yaml"
    path = Path(subscribers_file)
    if not path.exists():
        # Fallback to standard 3GPP TS 35.208 test SUPIs
        return [
            "imsi-001010000000001",
            "imsi-001010000000002",
            "imsi-274012001002086",
        ]
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
        subs = data.get("subscribers", [])
        return [str(s.get("supi")) for s in subs if s.get("supi")]
    except Exception:
        return [
            "imsi-001010000000001",
            "imsi-001010000000002",
            "imsi-274012001002086",
        ]


class BaseStation:
    """Represents a simulated 5G gNB or 4G eNB cell."""

    def __init__(
        self,
        cell_id: str,
        pci: int,
        band: str = "n41",
        pos: Tuple[float, float] = (0.0, 0.0),
        tx_power_dbm: float = P_TX_DBM_DEFAULT,
        cell_type: str = "gnb",
    ):
        self.id = str(cell_id)
        self.pci = int(pci)
        self.band = str(band).lower()
        self.fc_ghz = get_band_frequency(self.band)
        self.pos = (float(pos[0]), float(pos[1]))
        self.tx_power_dbm = float(tx_power_dbm)
        self.cell_type = str(cell_type).lower()

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "pci": self.pci,
            "band": self.band,
            "fc_ghz": self.fc_ghz,
            "pos": [self.pos[0], self.pos[1]],
            "tx_power_dbm": self.tx_power_dbm,
            "cell_type": self.cell_type,
        }


def compute_ssb_beam_index(cell_pos: Tuple[float, float], ue_pos: Tuple[float, float], num_beams: int = 8) -> int:
    """Compute directional 5G NR SSB beam index (0..7, 45 deg/sector) from cell to UE."""
    dx = ue_pos[0] - cell_pos[0]
    dy = ue_pos[1] - cell_pos[1]
    if abs(dx) < 1e-6 and abs(dy) < 1e-6:
        return 0
    angle_deg = (math.degrees(math.atan2(dy, dx)) + 360.0) % 360.0
    sector_deg = 360.0 / float(num_beams)
    return int(angle_deg // sector_deg) % num_beams


VALID_UE_MODES = ("sa", "nsa", "lte_only")


class UserEquipment:
    """Represents a simulated UE in the simulation world."""

    def __init__(
        self,
        ue_id: str,
        supi: str,
        pos: Tuple[float, float] = (0.0, 0.0),
        velocity: Tuple[float, float] = (0.0, 0.0),
        waypoints: Optional[List[Tuple[float, float]]] = None,
        mode: str = "sa",
    ):
        self.id = str(ue_id)
        self.supi = str(supi)
        self.pos = (float(pos[0]), float(pos[1]))
        self.velocity = (float(velocity[0]), float(velocity[1]))
        self.waypoints: List[Tuple[float, float]] = [
            (float(p[0]), float(p[1])) for p in (waypoints or [])
        ]
        norm_mode = str(mode or "sa").strip().lower()
        self.mode: str = norm_mode if norm_mode in VALID_UE_MODES else "sa"
        self.state: str = "RRC_IDLE"
        self.fgmm_state: str = "5GMM-DEREGISTERED"
        self.serving_cell: Optional[int] = None
        self.secondary_cell: Optional[int] = None
        self.ssb_beam_idx: Optional[int] = None
        self.rsrp_dbm: float = -140.0

    def to_dict(self) -> Dict[str, Any]:
        node = getattr(self, "real_node", None)
        state = self.state
        fgmm_state = self.fgmm_state
        serving_cell = self.serving_cell
        rsrp_dbm = self.rsrp_dbm

        if node is not None:
            state = getattr(node, "state", state)
            if hasattr(node, "fgmm_state") and node.fgmm_state:
                fgmm_state = node.fgmm_state
            elif hasattr(node, "nas") and hasattr(node.nas, "state") and node.nas.state:
                fgmm_state = node.nas.state
            if hasattr(node, "pci") and node.pci is not None:
                serving_cell = node.pci
            if hasattr(node, "latest_cell_rsrp") and serving_cell in node.latest_cell_rsrp:
                rsrp_dbm = node.latest_cell_rsrp[serving_cell]

        return {
            "id": self.id,
            "supi": self.supi,
            "pos": [self.pos[0], self.pos[1]],
            "velocity": [self.velocity[0], self.velocity[1]],
            "waypoints": [[p[0], p[1]] for p in self.waypoints],
            "mode": self.mode,
            "state": state,
            "fgmm_state": fgmm_state,
            "serving_cell": serving_cell,
            "secondary_cell": self.secondary_cell,
            "ssb_beam_idx": self.ssb_beam_idx,
            "rsrp_dbm": round(rsrp_dbm, 2),
        }


class SimulationWorld:
    """Coordinates spatial positions, base stations, UEs and Air medium synchronization."""

    def __init__(
        self,
        air_client: Optional[Any] = None,
        on_ue_position_changed: Optional[Callable[[str, Tuple[float, float]], None]] = None,
        subscribers_file: Optional[Union[str, Path]] = None,
        on_cell_added: Optional[Callable[[BaseStation], Any]] = None,
        on_ue_added: Optional[Callable[[UserEquipment], Any]] = None,
        on_mdt_recorded: Optional[Callable[[Dict[str, Any]], None]] = None,
        init_default_cells: bool = True,
    ):
        self.air_client = air_client
        self.on_ue_position_changed = on_ue_position_changed
        self.valid_supis = set(load_valid_supis(subscribers_file))
        self.on_cell_added = on_cell_added
        self.on_ue_added = on_ue_added
        self.on_mdt_recorded = on_mdt_recorded
        self.ue_air_clients: Dict[str, Any] = {}

        self.cells: Dict[str, BaseStation] = {}
        self.ues: Dict[str, UserEquipment] = {}
        self.mdt_logs: List[Dict[str, Any]] = []
        self._lock = threading.Lock()

        if init_default_cells:
            # Add default standard cell for initial convenience
            self.add_cell({
                "id": "gnb1",
                "pci": 1,
                "band": "n41",
                "pos": [0.0, 0.0],
                "tx_power_dbm": 46.0,
                "cell_type": "gnb",
            })

    def link_ue_node(self, ue_id: str, node: Any, air_client: Optional[Any] = None) -> None:
        """Link a real UE node entity and optional AirClient to this world entity."""
        with self._lock:
            if ue_id in self.ues:
                self.ues[ue_id].real_node = node
            if air_client is not None:
                self.ue_air_clients[ue_id] = air_client

    def link_cell_node(self, cell_id: str, node: Any, air_client: Optional[Any] = None) -> None:
        """Link a real gNB/eNB node entity and optional AirClient to this cell entity."""
        with self._lock:
            if cell_id in self.cells:
                self.cells[cell_id].real_node = node

    def record_mdt_log(
        self,
        x: float,
        y: float,
        rsrp: float,
        rsrq: float,
        timestamp: float,
        mdt_type: str = "logged",
        ue_id: str = "ue1",
    ) -> Dict[str, Any]:
        """Record an MDT measurement point (Immediate or Logged)."""
        entry = {
            "ue_id": str(ue_id),
            "x": float(x),
            "y": float(y),
            "rsrp": float(rsrp),
            "rsrq": float(rsrq),
            "timestamp": float(timestamp),
            "mdt_type": str(mdt_type),
        }
        with self._lock:
            self.mdt_logs.append(entry)
        if self.on_mdt_recorded:
            try:
                self.on_mdt_recorded(entry)
            except Exception as exc:
                logger.warning(f"Error in on_mdt_recorded hook: {exc}")
        return entry

    def get_mdt_logs(self, ue_id: Optional[str] = None) -> List[Dict[str, Any]]:
        """Retrieve recorded MDT logs, optionally filtered by ue_id."""
        with self._lock:
            if ue_id is not None:
                return [e for e in self.mdt_logs if e.get("ue_id") == ue_id]
            return list(self.mdt_logs)

    def _validate_coord(self, val: float, name: str) -> float:
        if not math.isfinite(val):
            raise ValueError(f"Coordinate {name} must be a finite number: {val}")
        if not (COORD_MIN_M <= val <= COORD_MAX_M):
            raise ValueError(
                f"Coordinate {name} ({val} m) exceeds allowed range [{COORD_MIN_M}, {COORD_MAX_M}]"
            )
        return float(val)

    def _validate_tx_power(self, val: float) -> float:
        if not math.isfinite(val):
            raise ValueError(f"Tx power must be a finite number: {val}")
        if not (TX_POWER_MIN_DBM <= val <= TX_POWER_MAX_DBM):
            raise ValueError(
                f"Tx power ({val} dBm) exceeds allowed range [{TX_POWER_MIN_DBM}, {TX_POWER_MAX_DBM}]"
            )
        return float(val)

    # -------------------------------------------------------------------------
    # Base Station Management
    # -------------------------------------------------------------------------

    def add_cell(self, data: Dict[str, Any]) -> BaseStation:
        with self._lock:
            if len(self.cells) >= MAX_CELLS:
                raise ValueError(f"Maximum base stations limit ({MAX_CELLS}) reached")

            cell_id = str(data.get("id", f"cell_{len(self.cells)+1}"))
            if cell_id in self.cells:
                raise ValueError(f"Cell ID '{cell_id}' already exists")

            pci = int(data.get("pci", 1))
            if any(c.pci == pci for c in self.cells.values()):
                raise ValueError(f"PCI {pci} is already in use by another cell")

            band = str(data.get("band", "n41")).lower()
            pos_raw = data.get("pos", [0.0, 0.0])
            if not isinstance(pos_raw, (list, tuple)) or len(pos_raw) < 2:
                raise ValueError("pos must be a list/tuple of [x, y] coordinates")
            x = self._validate_coord(float(pos_raw[0]), "x")
            y = self._validate_coord(float(pos_raw[1]), "y")

            tx_power = self._validate_tx_power(float(data.get("tx_power_dbm", P_TX_DBM_DEFAULT)))
            cell_type = str(data.get("cell_type", "gnb")).lower()

            cell = BaseStation(
                cell_id=cell_id,
                pci=pci,
                band=band,
                pos=(x, y),
                tx_power_dbm=tx_power,
                cell_type=cell_type,
            )
            self.cells[cell_id] = cell

            # Re-evaluate all UEs with new cell topology
            for ue in self.ues.values():
                self._update_ue_measurements_locked(ue)

        if self.on_cell_added:
            try:
                res = self.on_cell_added(cell)
                if inspect.isawaitable(res) or asyncio.iscoroutine(res):
                    cell._on_added_task = res
            except Exception as e:
                logger.error(f"Error in on_cell_added hook: {e}")

        return cell

    def update_cell(self, cell_id: str, data: Dict[str, Any]) -> BaseStation:
        with self._lock:
            if cell_id not in self.cells:
                raise KeyError(f"Cell '{cell_id}' not found")
            cell = self.cells[cell_id]

            if "pos" in data:
                pos_raw = data["pos"]
                if not isinstance(pos_raw, (list, tuple)) or len(pos_raw) < 2:
                    raise ValueError("pos must be [x, y]")
                cell.pos = (
                    self._validate_coord(float(pos_raw[0]), "x"),
                    self._validate_coord(float(pos_raw[1]), "y"),
                )

            if "tx_power_dbm" in data:
                cell.tx_power_dbm = self._validate_tx_power(float(data["tx_power_dbm"]))

            if "band" in data:
                cell.band = str(data["band"]).lower()
                cell.fc_ghz = get_band_frequency(cell.band)

            if "pci" in data:
                new_pci = int(data["pci"])
                if any(c.pci == new_pci and c.id != cell_id for c in self.cells.values()):
                    raise ValueError(f"PCI {new_pci} is already in use by another cell")
                cell.pci = new_pci

            for ue in self.ues.values():
                self._update_ue_measurements_locked(ue)

            return cell

    def delete_cell(self, cell_id: str) -> None:
        with self._lock:
            if cell_id not in self.cells:
                raise KeyError(f"Cell '{cell_id}' not found")
            del self.cells[cell_id]
            for ue in self.ues.values():
                self._update_ue_measurements_locked(ue)

    def get_cells(self) -> List[Dict[str, Any]]:
        with self._lock:
            return [c.to_dict() for c in self.cells.values()]

    # -------------------------------------------------------------------------
    # UE Management
    # -------------------------------------------------------------------------

    def add_ue(self, data: Dict[str, Any]) -> UserEquipment:
        with self._lock:
            if len(self.ues) >= MAX_UES:
                raise ValueError(f"Maximum UEs limit ({MAX_UES}) reached")

            ue_id = str(data.get("id", f"ue_{len(self.ues)+1}"))
            if ue_id in self.ues:
                raise ValueError(f"UE ID '{ue_id}' already exists")

            supi = str(data.get("supi", "")).strip()
            if not supi:
                raise ValueError("SUPI is required to add UE")
            if supi not in self.valid_supis:
                raise ValueError(f"SUPI '{supi}' is not present in subscriber database")

            pos_raw = data.get("pos", [0.0, 0.0])
            if not isinstance(pos_raw, (list, tuple)) or len(pos_raw) < 2:
                raise ValueError("pos must be [x, y]")
            x = self._validate_coord(float(pos_raw[0]), "x")
            y = self._validate_coord(float(pos_raw[1]), "y")

            vel_raw = data.get("velocity", [0.0, 0.0])
            vx = float(vel_raw[0]) if len(vel_raw) > 0 else 0.0
            vy = float(vel_raw[1]) if len(vel_raw) > 1 else 0.0

            waypoints_raw = data.get("waypoints", [])
            waypoints: List[Tuple[float, float]] = []
            for wp in waypoints_raw:
                if isinstance(wp, (list, tuple)) and len(wp) >= 2:
                    waypoints.append((
                        self._validate_coord(float(wp[0]), "wp_x"),
                        self._validate_coord(float(wp[1]), "wp_y"),
                    ))

            mode = str(data.get("mode", "sa")).strip().lower()
            if mode not in VALID_UE_MODES:
                raise ValueError(f"Unsupported UE mode '{mode}'; allowed: {', '.join(VALID_UE_MODES)}")

            ue = UserEquipment(
                ue_id=ue_id,
                supi=supi,
                pos=(x, y),
                velocity=(vx, vy),
                waypoints=waypoints,
                mode=mode,
            )
            self._update_ue_measurements_locked(ue)
            self.ues[ue_id] = ue

        # Sync position with AirProcess
        self._notify_position(ue_id, (x, y))

        if self.on_ue_added:
            try:
                res = self.on_ue_added(ue)
                if inspect.isawaitable(res) or asyncio.iscoroutine(res):
                    ue._on_added_task = res
            except Exception as e:
                logger.error(f"Error in on_ue_added hook: {e}")
        return ue

    def update_ue_position(self, ue_id: str, x: float, y: float) -> UserEquipment:
        val_x = self._validate_coord(float(x), "x")
        val_y = self._validate_coord(float(y), "y")
        with self._lock:
            if ue_id not in self.ues:
                raise KeyError(f"UE '{ue_id}' not found")
            ue = self.ues[ue_id]
            ue.pos = (val_x, val_y)
            self._update_ue_measurements_locked(ue)

        self._notify_position(ue_id, (val_x, val_y))
        return ue

    def update_ue_motion(
        self,
        ue_id: str,
        velocity: Optional[Tuple[float, float]] = None,
        waypoints: Optional[List[Tuple[float, float]]] = None,
    ) -> UserEquipment:
        with self._lock:
            if ue_id not in self.ues:
                raise KeyError(f"UE '{ue_id}' not found")
            ue = self.ues[ue_id]
            if velocity is not None:
                ue.velocity = (float(velocity[0]), float(velocity[1]))
            if waypoints is not None:
                ue.waypoints = [
                    (self._validate_coord(float(p[0]), "wp_x"), self._validate_coord(float(p[1]), "wp_y"))
                    for p in waypoints
                ]
            return ue

    def update_ue_state(
        self,
        ue_id: str,
        state: Optional[str] = None,
        fgmm_state: Optional[str] = None,
        serving_cell: Optional[int] = None,
    ) -> None:
        with self._lock:
            if ue_id in self.ues:
                ue = self.ues[ue_id]
                if state:
                    ue.state = str(state)
                if fgmm_state:
                    ue.fgmm_state = str(fgmm_state)
                if serving_cell is not None:
                    ue.serving_cell = int(serving_cell)

    def update_ue_mode(
        self,
        ue_id: str,
        mode: Optional[str] = None,
        add_scg: Optional[bool] = None,
    ) -> UserEquipment:
        """Update UE radio capability mode (sa / nsa / lte_only) or toggle NSA 5G SCG addition."""
        with self._lock:
            if ue_id not in self.ues:
                raise KeyError(f"UE '{ue_id}' not found")
            ue = self.ues[ue_id]
            if mode is not None:
                norm_mode = str(mode).strip().lower()
                if norm_mode not in VALID_UE_MODES:
                    raise ValueError(f"Unsupported UE mode '{mode}'")
                ue.mode = norm_mode
                ue.serving_cell = None
                ue.secondary_cell = None
                ue.ssb_beam_idx = None
                ue.state = "RRC_IDLE"
                self._update_ue_measurements_locked(ue)

            if add_scg is True:
                if ue.mode != "nsa":
                    raise ValueError("5G SCG Addition (EN-DC) chỉ áp dụng cho UE chế độ 5G NSA")
                anchor = next(
                    (c for c in self.cells.values() if c.pci == ue.serving_cell and c.cell_type == "enb"),
                    None,
                )
                if anchor is None:
                    raise ValueError("5G NSA yêu cầu UE phải bắt vào 4G eNB Anchor trước khi gắn thêm 5G gNB")
                best_gnb = None
                best_rsrp = -999.0
                for c in self.cells.values():
                    if c.cell_type != "gnb":
                        continue
                    d = max(10.0, math.hypot(ue.pos[0] - c.pos[0], ue.pos[1] - c.pos[1]))
                    r = compute_rsrp(d2d_m=d, p_tx_dbm=c.tx_power_dbm, fc_ghz=c.fc_ghz)
                    if r > best_rsrp:
                        best_rsrp = r
                        best_gnb = c
                if best_gnb is None or best_rsrp < -115.0:
                    raise ValueError("Không tìm thấy trạm 5G gNB đạt ngưỡng Event B1 (>= -115 dBm) gần UE")
                ue.secondary_cell = best_gnb.pci
                ue.ssb_beam_idx = compute_ssb_beam_index(best_gnb.pos, ue.pos)
                ue.state = "RRC_CONNECTED (NSA 4G+5G)"
            elif add_scg is False:
                ue.secondary_cell = None
                ue.ssb_beam_idx = None
                if ue.serving_cell is not None:
                    ue.state = "RRC_CONNECTED (LTE Anchor)"
            return ue

    def delete_ue(self, ue_id: str) -> None:
        with self._lock:
            if ue_id not in self.ues:
                raise KeyError(f"UE '{ue_id}' not found")
            del self.ues[ue_id]

    def get_ues(self) -> List[Dict[str, Any]]:
        with self._lock:
            return [u.to_dict() for u in self.ues.values()]

    # -------------------------------------------------------------------------
    # Measurements and Synchronization
    # -------------------------------------------------------------------------

    def _update_ue_measurements_locked(self, ue: UserEquipment) -> None:
        """Calculate RSRP and determine best serving cell respecting UE mode (sa / nsa / lte_only)."""
        if not self.cells:
            ue.rsrp_dbm = -140.0
            ue.serving_cell = None
            ue.secondary_cell = None
            ue.ssb_beam_idx = None
            return

        measured_gnbs: List[Tuple[float, BaseStation]] = []
        measured_enbs: List[Tuple[float, BaseStation]] = []

        for cell in self.cells.values():
            dist = max(10.0, math.hypot(ue.pos[0] - cell.pos[0], ue.pos[1] - cell.pos[1]))
            rsrp = compute_rsrp(d2d_m=dist, p_tx_dbm=cell.tx_power_dbm, fc_ghz=cell.fc_ghz)
            if cell.cell_type == "enb":
                measured_enbs.append((rsrp, cell))
            else:
                measured_gnbs.append((rsrp, cell))

        measured_gnbs.sort(key=lambda x: x[0], reverse=True)
        measured_enbs.sort(key=lambda x: x[0], reverse=True)

        best_rsrp = -140.0
        best_cell: Optional[BaseStation] = None

        if ue.mode == "lte_only":
            ue.secondary_cell = None
            ue.ssb_beam_idx = None
            if measured_enbs:
                best_rsrp, best_cell = measured_enbs[0]
            else:
                ue.rsrp_dbm = -140.0
                ue.serving_cell = None
                return
        elif ue.mode == "nsa":
            if measured_enbs:
                best_rsrp, best_cell = measured_enbs[0]
            else:
                ue.rsrp_dbm = -140.0
                ue.serving_cell = None
                ue.secondary_cell = None
                ue.ssb_beam_idx = None
                return
            # Maintain active SCG only if explicitly attached and still in B1 range
            if ue.secondary_cell is not None:
                scg_match = next(((r, c) for r, c in measured_gnbs if c.pci == ue.secondary_cell), None)
                if scg_match and scg_match[0] >= -115.0:
                    ue.ssb_beam_idx = compute_ssb_beam_index(scg_match[1].pos, ue.pos)
                else:
                    ue.secondary_cell = None
                    ue.ssb_beam_idx = None
        else:
            # 5G SA: prefer reachable 5G gNB (with SSB Beam), fallback to 4G eNB if no gNB exists/reachable
            ue.secondary_cell = None
            if measured_gnbs and measured_gnbs[0][0] >= -120.0:
                best_rsrp, best_cell = measured_gnbs[0]
                ue.ssb_beam_idx = compute_ssb_beam_index(best_cell.pos, ue.pos)
            elif measured_enbs:
                best_rsrp, best_cell = measured_enbs[0]
                ue.ssb_beam_idx = None
            elif measured_gnbs:
                best_rsrp, best_cell = measured_gnbs[0]
                ue.ssb_beam_idx = compute_ssb_beam_index(best_cell.pos, ue.pos)

        ue.rsrp_dbm = best_rsrp
        if best_cell is not None:
            if ue.serving_cell is None or ue.state == "RRC_IDLE" or ue.mode in ("lte_only", "nsa"):
                ue.serving_cell = best_cell.pci
            else:
                # Ensure serving cell still exists in world
                if not any(c.pci == ue.serving_cell for c in self.cells.values()):
                    ue.serving_cell = best_cell.pci

    def _notify_position(self, ue_id: str, pos: Tuple[float, float]) -> None:
        # 1. Notify AirProcess via AirClient if present
        if self.air_client and hasattr(self.air_client, "update_position"):
            try:
                self.air_client.update_position(pos[0], pos[1])
            except Exception as e:
                pass
        if hasattr(self, "ue_air_clients") and ue_id in self.ue_air_clients:
            try:
                self.ue_air_clients[ue_id].update_position(pos[0], pos[1])
            except Exception:
                pass
        with self._lock:
            ue_obj = self.ues.get(ue_id)
            real_node = getattr(ue_obj, "real_node", None) if ue_obj else None
        if real_node is not None and hasattr(real_node, "pos"):
            real_node.pos = (float(pos[0]), float(pos[1]))

        # 2. Invoke local callback if registered
        if self.on_ue_position_changed:
            try:
                self.on_ue_position_changed(ue_id, pos)
            except Exception:
                pass

    def compute_rsrp_grid(
        self,
        min_x: float = -500.0,
        max_x: float = 500.0,
        min_y: float = -500.0,
        max_y: float = 500.0,
        step_m: float = 50.0,
    ) -> Dict[str, Any]:
        """Compute RSRP matrix across 2D grid for client-side heatmap overlay."""
        min_x = max(COORD_MIN_M, float(min_x))
        max_x = min(COORD_MAX_M, float(max_x))
        min_y = max(COORD_MIN_M, float(min_y))
        max_y = min(COORD_MAX_M, float(max_y))
        step_m = max(10.0, float(step_m))

        with self._lock:
            cells_copy = list(self.cells.values())

        xs = []
        x = min_x
        while x <= max_x:
            xs.append(x)
            x += step_m

        ys = []
        y = min_y
        while y <= max_y:
            ys.append(y)
            y += step_m

        grid: List[List[float]] = []
        for curr_y in ys:
            row: List[float] = []
            for curr_x in xs:
                if not cells_copy:
                    row.append(-140.0)
                    continue
                best_val = -999.0
                for cell in cells_copy:
                    d = max(10.0, math.hypot(curr_x - cell.pos[0], curr_y - cell.pos[1]))
                    r = compute_rsrp(d2d_m=d, p_tx_dbm=cell.tx_power_dbm, fc_ghz=cell.fc_ghz)
                    if r > best_val:
                        best_val = r
                row.append(round(best_val, 1))
            grid.append(row)

        return {
            "min_x": min_x,
            "max_x": max_x,
            "min_y": min_y,
            "max_y": max_y,
            "step_m": step_m,
            "xs": xs,
            "ys": ys,
            "grid": grid,
        }

    def get_state(self) -> Dict[str, Any]:
        """Return serialized state of all entities in the simulation world."""
        with self._lock:
            return {
                "cells": [c.to_dict() for c in self.cells.values()],
                "ues": [u.to_dict() for u in self.ues.values()],
            }
