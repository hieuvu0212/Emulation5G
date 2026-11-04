"""gNB Periodic System Information Broadcast (Task T0.6).

Broadcasts MIB (every 80 ms), SIB1 (every 160 ms), SI#1 (every 160 ms), SI#2 (every 320 ms)
in virtual time via LocalClock.
Adheres to 3GPP TS 38.331 and PLAN §8.4 (using clock.call_at, no time.sleep).
"""

import logging
from typing import Any, Callable, Dict, List, Optional
import uuid
import yaml

from emu5g.common.simclock import LocalClock
from emu5g.common.trace import make_trace_event
from emu5g.rrc.nr_broadcast import (
    build_default_mib,
    build_default_sib1,
    build_default_sib2,
    build_default_sib3,
    build_default_sib4,
    build_default_sib5,
    build_system_information,
    encode_mib,
    encode_sib1,
    encode_system_information,
)

logger = logging.getLogger(__name__)

MIB_PERIOD_MS = 80
SIB1_PERIOD_MS = 160
SI1_PERIOD_MS = 160
SI2_PERIOD_MS = 320

VALID_Q_OFFSET_DB = {
    -24, -22, -20, -18, -16, -14, -12, -10, -8, -6, -5, -4, -3, -2, -1,
    0, 1, 2, 3, 4, 5, 6, 8, 10, 12, 14, 16, 18, 20, 22, 24
}


def _load_default_q_rxlevmin_field() -> int:
    try:
        with open("radio_config.yaml", "r", encoding="utf-8") as f:
            cfg = yaml.safe_load(f)
            cells = cfg.get("cells", {})
            for cname, cinfo in cells.items():
                if "q_rxlevmin_dbm" in cinfo:
                    val = cinfo["q_rxlevmin_dbm"]
                    return int(val) // 2
    except Exception:
        pass
    return -60


_DEFAULT_Q_RXLEVMIN_FIELD = _load_default_q_rxlevmin_field()


class GnbBroadcaster:
    """Manages periodic MIB, SIB1, and SystemInformation broadcasting in virtual time."""

    def __init__(
        self,
        cell_id: str,
        clock: LocalClock,
        pci: int = 1,
        tac: int = 1,
        q_rxlevmin_field: int = _DEFAULT_Q_RXLEVMIN_FIELD,
        cell_barred: str = "notBarred",
        cell_cfg: Optional[Dict[str, Any]] = None,
        broadcast_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
        trace_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
        run_id: Optional[str] = None,
    ):
        self.cell_id = cell_id
        self.clock = clock
        self.pci = pci
        self.tac = tac
        self.cell_identity = pci
        self.cell_barred = cell_barred
        self.p_max_dbm = 23
        self.neighbors: List[Dict[str, Any]] = []
        self.run_id = run_id or str(uuid.uuid4())

        # Check cell_cfg or load from radio_config.yaml
        cfg_all: Dict[str, Any] = {}
        if cell_cfg is None:
            try:
                with open("radio_config.yaml", "r", encoding="utf-8") as f:
                    cfg_all = yaml.safe_load(f) or {}
                    cell_cfg = cfg_all.get("cells", {}).get(cell_id, {})
            except Exception:
                cell_cfg = {}
        else:
            try:
                with open("radio_config.yaml", "r", encoding="utf-8") as f:
                    cfg_all = yaml.safe_load(f) or {}
            except Exception:
                cfg_all = {}

        if cell_cfg:
            if "pci" in cell_cfg:
                self.pci = int(cell_cfg["pci"])
            if "tac" in cell_cfg:
                self.tac = int(cell_cfg["tac"])
            if "cell_identity" in cell_cfg:
                self.cell_identity = int(cell_cfg["cell_identity"])
            elif "cell_id" in cell_cfg:
                self.cell_identity = int(cell_cfg["cell_id"])
            elif "cellIdentity" in cell_cfg:
                self.cell_identity = int(cell_cfg["cellIdentity"])

            if not isinstance(self.cell_identity, int) or self.cell_identity < 0 or self.cell_identity > (2**36 - 1):
                raise ValueError(f"Invalid cell_identity: {self.cell_identity}. Must be integer in range 0..2^36-1")

            all_cells = cfg_all.get("cells", {})
            for other_cid, other_info in all_cells.items():
                if other_cid != cell_id and isinstance(other_info, dict):
                    other_id = other_info.get("cell_identity", other_info.get("cell_id", other_info.get("cellIdentity")))
                    if other_id is not None and int(other_id) == self.cell_identity:
                        raise ValueError(f"Duplicate cell_identity: {self.cell_identity} matches cell {other_cid}")

            if "cell_barred" in cell_cfg:
                self.cell_barred = str(cell_cfg["cell_barred"])

            if "p_max_dbm" in cell_cfg:
                pm = cell_cfg["p_max_dbm"]
                if not isinstance(pm, int) or pm < -30 or pm > 33:
                    raise ValueError(f"Invalid p_max_dbm: {pm}. Must be integer in range -30..33")
                self.p_max_dbm = pm

            if "neighbors" in cell_cfg:
                for n in cell_cfg.get("neighbors", []):
                    target_cell = n.get("cell", "")
                    if all_cells and target_cell not in all_cells:
                        raise ValueError(f"Unknown neighbor cell: {target_cell!r} in neighbors[].cell")
                    q_off_db = n.get("q_offset_db", 0)
                    if q_off_db not in VALID_Q_OFFSET_DB:
                        raise ValueError(f"Invalid q_offset_db: {q_off_db}. Must belong to Q-OffsetRange")
                    target_pci = all_cells.get(target_cell, {}).get("pci", 2)
                    q_off_str = f"dB{int(q_off_db)}"
                    self.neighbors.append({"physCellId": int(target_pci), "q-OffsetCell": q_off_str})

            if "q_rxlevmin_dbm" in cell_cfg:
                dbm = cell_cfg["q_rxlevmin_dbm"]
                if dbm % 2 != 0 or dbm < -140 or dbm > -44:
                    raise ValueError(f"q_rxlevmin_dbm must be even integer in [-140, -44], got {dbm}")
                if q_rxlevmin_field == _DEFAULT_Q_RXLEVMIN_FIELD:
                    q_rxlevmin_field = dbm // 2

        self.q_rxlevmin_field = q_rxlevmin_field
        self.broadcast_callback = broadcast_callback
        self.trace_callback = trace_callback

        self.mib_count = 0
        self.sib1_count = 0
        self.si1_count = 0
        self.si2_count = 0
        self._running = False
        self._next_mib_time = 0
        self._next_sib1_time = 0
        self._next_si1_time = 0
        self._next_si2_time = 0

    def start(self, start_time_ms: Optional[int] = None) -> None:
        """Start periodic broadcast at given virtual time (defaults to clock.now_ms())."""
        if self._running:
            return
        self._running = True
        t0 = self.clock.now_ms() if start_time_ms is None else start_time_ms
        self._next_mib_time = t0
        self._next_sib1_time = t0
        self._next_si1_time = t0
        self._next_si2_time = t0

        self.clock.call_at(self._next_mib_time, self._on_broadcast_mib)
        self.clock.call_at(self._next_sib1_time, self._on_broadcast_sib1)
        self.clock.call_at(self._next_si1_time, self._on_broadcast_si1)
        self.clock.call_at(self._next_si2_time, self._on_broadcast_si2)

    def stop(self) -> None:
        """Stop periodic broadcast."""
        self._running = False

    def _on_broadcast_mib(self) -> None:
        if not self._running:
            return
        current_time_ms = self.clock.now_ms()
        self.mib_count += 1

        # Derive 6-bit SFN MSB from virtual time (1 frame = 10 ms, SFN spans 0..1023)
        radio_frame = (current_time_ms // 10) % 1024
        sfn_msb = (radio_frame >> 4) & 0x3F

        try:
            mib_val = build_default_mib(sfn_msb=sfn_msb, cell_barred=self.cell_barred)
            mib_bytes = encode_mib(mib_val)
        except Exception as e:
            logger.error(f"Failed to encode MIB: {e}")
            self.stop()
            return
        mib_hex = mib_bytes.hex()

        event = make_trace_event(
            run_id=self.run_id,
            ts_sim_ms=current_time_ms,
            src=self.cell_id,
            dst="Broadcast",
            kind="msg",
            name="NR MIB",
            proto="nr-rrc",
            iface="Uu",
            channel="nr-rrc.bcch.bch",
            raw_hex=mib_hex,
            msg_type="BROADCAST",
            source_id=self.cell_id,
            pci=self.pci,
            sfn_msb=sfn_msb,
            cell_barred=self.cell_barred,
        )

        if self.broadcast_callback:
            try:
                self.broadcast_callback(event)
            except Exception as e:
                logger.error(f"Error in broadcast_callback for MIB: {e}")

        if self.trace_callback:
            try:
                self.trace_callback(event)
            except Exception as e:
                logger.error(f"Error in trace_callback for MIB: {e}")

        self._next_mib_time += MIB_PERIOD_MS
        self.clock.call_at(self._next_mib_time, self._on_broadcast_mib)

    def _on_broadcast_sib1(self) -> None:
        if not self._running:
            return
        current_time_ms = self.clock.now_ms()
        self.sib1_count += 1

        try:
            sib1_val = build_default_sib1(
                q_rxlevmin=self.q_rxlevmin_field,
                tac=self.tac,
                cell_id=self.cell_identity,
                p_max=self.p_max_dbm,
            )
            sib1_bytes = encode_sib1(sib1_val)
        except Exception as e:
            logger.error(f"Failed to encode SIB1: {e}")
            self.stop()
            return
        sib1_hex = sib1_bytes.hex()

        event = make_trace_event(
            run_id=self.run_id,
            ts_sim_ms=current_time_ms,
            src=self.cell_id,
            dst="Broadcast",
            kind="msg",
            name="NR SIB1",
            proto="nr-rrc",
            iface="Uu",
            channel="nr-rrc.bcch.dl.sch",
            raw_hex=sib1_hex,
            msg_type="BROADCAST",
            source_id=self.cell_id,
            pci=self.pci,
            q_rxlevmin_field=self.q_rxlevmin_field,
        )

        if self.broadcast_callback:
            try:
                self.broadcast_callback(event)
            except Exception as e:
                logger.error(f"Error in broadcast_callback for SIB1: {e}")

        if self.trace_callback:
            try:
                self.trace_callback(event)
            except Exception as e:
                logger.error(f"Error in trace_callback for SIB1: {e}")

        self._next_sib1_time += SIB1_PERIOD_MS
        self.clock.call_at(self._next_sib1_time, self._on_broadcast_sib1)

    def _on_broadcast_si1(self) -> None:
        if not self._running:
            return
        current_time_ms = self.clock.now_ms()
        self.si1_count += 1

        try:
            sib2_val = build_default_sib2(q_rxlevmin=self.q_rxlevmin_field)
            sib3_val = build_default_sib3(intra_freq_neigh_cell_list=self.neighbors if self.neighbors else None)
            si1_val = build_system_information([("sib2", sib2_val), ("sib3", sib3_val)])
            si1_bytes = encode_system_information(si1_val)
        except Exception as e:
            logger.error(f"Failed to encode SystemInformation (SI1): {e}")
            self.stop()
            return

        event = make_trace_event(
            run_id=self.run_id,
            ts_sim_ms=current_time_ms,
            src=self.cell_id,
            dst="Broadcast",
            kind="msg",
            name="SystemInformation",
            proto="nr-rrc",
            iface="Uu",
            channel="nr-rrc.bcch.dl.sch",
            raw_hex=si1_bytes.hex(),
            msg_type="BROADCAST",
            source_id=self.cell_id,
            pci=self.pci,
        )

        if self.broadcast_callback:
            try:
                self.broadcast_callback(event)
            except Exception as e:
                logger.error(f"Error in broadcast_callback for SI1: {e}")

        if self.trace_callback:
            try:
                self.trace_callback(event)
            except Exception as e:
                logger.error(f"Error in trace_callback for SI1: {e}")

        self._next_si1_time += SI1_PERIOD_MS
        self.clock.call_at(self._next_si1_time, self._on_broadcast_si1)

    def _on_broadcast_si2(self) -> None:
        if not self._running:
            return
        current_time_ms = self.clock.now_ms()
        self.si2_count += 1

        try:
            sib4_val = build_default_sib4()
            sib5_val = build_default_sib5()
            si2_val = build_system_information([("sib4", sib4_val), ("sib5", sib5_val)])
            si2_bytes = encode_system_information(si2_val)
        except Exception as e:
            logger.error(f"Failed to encode SystemInformation (SI2): {e}")
            self.stop()
            return

        event = make_trace_event(
            run_id=self.run_id,
            ts_sim_ms=current_time_ms,
            src=self.cell_id,
            dst="Broadcast",
            kind="msg",
            name="SystemInformation",
            proto="nr-rrc",
            iface="Uu",
            channel="nr-rrc.bcch.dl.sch",
            raw_hex=si2_bytes.hex(),
            msg_type="BROADCAST",
            source_id=self.cell_id,
            pci=self.pci,
        )

        if self.broadcast_callback:
            try:
                self.broadcast_callback(event)
            except Exception as e:
                logger.error(f"Error in broadcast_callback for SI2: {e}")

        if self.trace_callback:
            try:
                self.trace_callback(event)
            except Exception as e:
                logger.error(f"Error in trace_callback for SI2: {e}")

        self._next_si2_time += SI2_PERIOD_MS
        self.clock.call_at(self._next_si2_time, self._on_broadcast_si2)
