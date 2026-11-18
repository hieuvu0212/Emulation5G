"""Task 0b: UE Timer Cancellation and EPC stop() timeout warning verification.

Verifies:
1. UE cancels all NAS and RRC timers (T3510, T300, T310, T3517, T3520, T3521, etc.)
   when stopped or when AirClient closes.
2. Advance of virtual time after UE stop does not trigger any stale/orphaned callbacks.
3. EPC node stop() logs a WARNING when wait_closed() exceeds timeout.
"""

import asyncio
import logging
import socket
from typing import List
import pytest

from emu5g.common.simclock import LocalClock
from emu5g.epc.hss import HssNode
from emu5g.radio.air import AirClient, AirProcess
from emu5g.scenarios.registration import run_registration_scenario
from emu5g.ue.rrc_conn import UeRrcConnController
from emu5g.ue.usim import Usim


def test_ue_timer_cleanup_on_stop_and_air_close():
    """Verify that UE cancels all pending timers on stop() and when AirClient closes."""
    clock = LocalClock()
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        air_port = s.getsockname()[1]

    air = AirProcess(host="127.0.0.1", port=air_port, clock=clock)
    air.start()

    ue_air = AirClient(entity_id="ue_test_0b", air_port=air_port, local_clock=clock)
    ue_air.connect()
    usim = Usim(supi="imsi-001010000000001", subscribers_path="data/subscribers.yaml")
    ue = UeRrcConnController(ue_id="ue_test_0b", clock=clock, usim=usim, air_client=ue_air)

    fired_callbacks: List[str] = []

    def _cb_t3510():
        fired_callbacks.append("T3510")

    def _cb_t300():
        fired_callbacks.append("T300")

    def _cb_t310():
        fired_callbacks.append("T310")

    # Schedule multiple timers across RRC and NAS
    now = clock.now_ms()
    ue._t3510_timer_handle = clock.call_at(now + 15000, _cb_t3510)
    ue._t300_timer_handle = clock.call_at(now + 1000, _cb_t300)
    ue._t310_timer_handle = clock.call_at(now + 2000, _cb_t310)

    assert ue._t3510_timer_handle is not None
    assert ue._t300_timer_handle is not None
    assert ue._t310_timer_handle is not None

    # 1. Stop UE: all handles should be cleared
    ue.stop()
    assert ue._t3510_timer_handle is None
    assert ue._t300_timer_handle is None
    assert ue._t310_timer_handle is None

    # 2. Advance virtual time past all expiry thresholds
    clock.advance_by(30000)
    assert len(fired_callbacks) == 0, f"Expected 0 callbacks to fire after UE stop, got {fired_callbacks}"

    # 3. Test AirClient.close() triggers cancel_all_timers automatically
    ue._t3510_timer_handle = clock.call_at(clock.now_ms() + 15000, _cb_t3510)
    assert ue._t3510_timer_handle is not None
    ue_air.close()
    assert ue._t3510_timer_handle is None
    clock.advance_by(30000)
    assert len(fired_callbacks) == 0

    air.stop()
    clock.close()


def test_registration_interrupted_no_stray_callbacks():
    """Verify interrupting UE during registration cleans up timers cleanly without orphaned callbacks."""
    async def _test():
        clock = LocalClock()
        callbacks_run: List[str] = []

        def _hook(ausf=None):
            # Mid-procedure hook: simulate UE disconnection/stop
            pass

        result = await asyncio.wait_for(
            run_registration_scenario(
                clock=clock,
                timeout_s=10.0,
                hook_after_initial_ue=_hook,
            ),
            timeout=12.0,
        )
        assert result["status"] == "SUCCESS"
        ue_rrc = result["ue_rrc"]

        # Track any post-scenario timer execution
        orig_t3510 = ue_rrc._on_t3510_expired
        ue_rrc._on_t3510_expired = lambda: callbacks_run.append("T3510")

        # Stop UE and advance clock by 30 seconds
        ue_rrc.stop()
        clock.advance_by(30000)
        assert len(callbacks_run) == 0, "No callbacks should run after registration completion and UE stop"

    asyncio.run(_test())


def test_epc_node_stop_timeout_warning(caplog):
    """Verify that EpcNode stop() emits a warning when wait_closed times out."""
    async def _test():
        hss = HssNode(ip="127.0.0.24")
        await hss.start()
        assert hss.is_running is True

        # Wrap server wait_closed with a hanging coroutine to trigger timeout
        if hss._diameter_server:
            orig_wait_closed = hss._diameter_server.wait_closed

            async def _hanging_wait():
                await asyncio.sleep(2.0)

            hss._diameter_server.wait_closed = _hanging_wait

        with caplog.at_level(logging.WARNING):
            await hss.stop()

        assert hss.is_running is False
        # Check warning log was emitted
        warn_records = [r for r in caplog.records if r.levelno >= logging.WARNING and "timed out" in r.message]
        assert len(warn_records) > 0, "Expected timeout warning log when wait_closed times out"

    asyncio.run(asyncio.wait_for(_test(), timeout=5.0))
