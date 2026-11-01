"""gNB Periodic System Information Broadcast (Task T0.6).

Broadcasts MIB (every 80 ms) and SIB1 (every 160 ms) in virtual time via LocalClock.
Adheres to 3GPP TS 38.331 and PLAN §8.4 (using clock.call_at, no time.sleep).
"""

import logging
from typing import Any, Callable, Dict, Optional

from emu5g.common.simclock import LocalClock
from emu5g.rrc.nr_broadcast import (
    build_default_mib,
    build_default_sib1,
    encode_mib,
    encode_sib1,
)

logger = logging.getLogger(__name__)

MIB_PERIOD_MS = 80
SIB1_PERIOD_MS = 160


class GnbBroadcaster:
    """Manages periodic MIB and SIB1 broadcasting in virtual time."""

    def __init__(
        self,
        cell_id: str,
        clock: LocalClock,
        pci: int = 1,
        tac: int = 1,
        q_rxlevmin_field: int = -60,  # -120 dBm (field value * 2)
        cell_barred: str = "notBarred",
        broadcast_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
        trace_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
    ):
        self.cell_id = cell_id
        self.clock = clock
        self.pci = pci
        self.tac = tac
        self.q_rxlevmin_field = q_rxlevmin_field
        self.cell_barred = cell_barred
        self.broadcast_callback = broadcast_callback
        self.trace_callback = trace_callback

        self.mib_count = 0
        self.sib1_count = 0
        self._running = False
        self._next_mib_time = 0
        self._next_sib1_time = 0

    def start(self, start_time_ms: Optional[int] = None) -> None:
        """Start periodic broadcast at given virtual time (defaults to clock.now_ms())."""
        if self._running:
            return
        self._running = True
        t0 = self.clock.now_ms() if start_time_ms is None else start_time_ms
        self._next_mib_time = t0
        self._next_sib1_time = t0

        self.clock.call_at(self._next_mib_time, self._on_broadcast_mib)
        self.clock.call_at(self._next_sib1_time, self._on_broadcast_sib1)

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

        mib_val = build_default_mib(sfn_msb=sfn_msb, cell_barred=self.cell_barred)
        mib_bytes = encode_mib(mib_val)
        mib_hex = mib_bytes.hex()

        event = {
            "msg_type": "BROADCAST",
            "source_id": self.cell_id,
            "pci": self.pci,
            "proto": "nr-rrc",
            "channel": "nr-rrc.bcch.bch",
            "name": "NR MIB",
            "raw_hex": mib_hex,
            "kind": "msg",
            "ts_sim_ms": current_time_ms,
            "sfn_msb": sfn_msb,
            "cell_barred": self.cell_barred,
        }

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

        sib1_val = build_default_sib1(
            q_rxlevmin=self.q_rxlevmin_field,
            tac=self.tac,
            cell_id=self.pci,
        )
        sib1_bytes = encode_sib1(sib1_val)
        sib1_hex = sib1_bytes.hex()

        event = {
            "msg_type": "BROADCAST",
            "source_id": self.cell_id,
            "pci": self.pci,
            "proto": "nr-rrc",
            "channel": "nr-rrc.bcch.dl.sch",
            "name": "NR SIB1",
            "raw_hex": sib1_hex,
            "kind": "msg",
            "ts_sim_ms": current_time_ms,
            "q_rxlevmin_field": self.q_rxlevmin_field,
        }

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
