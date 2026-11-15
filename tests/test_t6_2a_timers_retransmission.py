"""Tests for Task T6.2a: 3GPP Timers and Retransmission FSM (T3550, T3560, T3510, T3512, T3517).

References:
- 3GPP TS 24.501 §5.5.1.2.7: Abnormal cases on the network side (Timer T3550, max 4 retransmissions).
- 3GPP TS 24.501 §5.4.1.5: Abnormal cases on the network side (Timer T3560, max 4 retransmissions).
- 3GPP TS 24.501 §5.5.1.2.6: Abnormal cases in the UE (Timer T3510, registration attempt counter = 5).
- 3GPP TS 24.501 §5.5.1.2: Periodic registration updating (Timer T3512, no standalone retransmissions).
- 3GPP TS 24.501 §5.6.1.5: Abnormal cases in the UE (Timer T3517, abort on first expiry, no retransmission).
- 3GPP TS 24.501 §10.2: 5GS timers table.
"""

from __future__ import annotations

import asyncio
from typing import Any, Dict, List
import pytest

from emu5g.amf.auth import AmfAuthController
from emu5g.amf.registration import AmfRegistrationController
from emu5g.amf.ue_ctx import AmfUeContext
from emu5g.common.simclock import LocalClock
from emu5g.nas.fgmm import decode_registration_request
from emu5g.protocols.pdcp import PdcpEntity
from emu5g.ue.nas import UeNas
from emu5g.ue.rrc_conn import (
    STATE_RRC_CONNECTED,
    STATE_RRC_IDLE,
    UeRrcConnController,
)
from emu5g.ue.usim import Usim


class AirClientStub:
    """In-memory test AirClient for deterministic RRC testing."""

    def __init__(self, entity_id: str) -> None:
        self.entity_id = entity_id
        self.sent: List[Dict[str, Any]] = []
        self.on_message_callback = None
        self.sock = object()

    def send(self, msg: Dict[str, Any]) -> None:
        self.sent.append(msg)


def test_1_t3550_retransmission_and_expiry_abort():
    """Test 1: Timer T3550 (6s) retransmits Registration Accept 4 times, then aborts on 5th expiry."""
    clock = LocalClock(timeout_s=100.0)
    clock.on_tick(0)

    retransmissions: List[bytes] = []

    def retransmit_cb(ctx: AmfUeContext, pdu: bytes) -> None:
        retransmissions.append(pdu)

    reg_ctrl = AmfRegistrationController(clock=clock, t3550_ms=6000)
    reg_ctrl.retransmit_callback = retransmit_cb

    ctx = AmfUeContext(amf_ue_ngap_id=1, ran_ue_ngap_id=1)
    ctx.state = "5GMM-COMMON-PROCEDURE-INITIATED"
    ctx.last_registration_accept = b"\x7e\x01\x00\x00\x00\x00\x42\x01"

    # Start T3550
    reg_ctrl.start_t3550(ctx)
    assert ctx.t3550_handle is not None

    # T = 6000 ms: Expiry 1 (Retransmission 1)
    clock.on_tick(6000)
    assert getattr(ctx, "t3550_retransmission_count", 0) == 1
    assert len(retransmissions) == 1
    assert not getattr(ctx, "t3550_aborted", False)

    # T = 12000 ms: Expiry 2 (Retransmission 2)
    clock.on_tick(12000)
    assert getattr(ctx, "t3550_retransmission_count", 0) == 2
    assert len(retransmissions) == 2

    # T = 18000 ms: Expiry 3 (Retransmission 3)
    clock.on_tick(18000)
    assert getattr(ctx, "t3550_retransmission_count", 0) == 3
    assert len(retransmissions) == 3

    # T = 24000 ms: Expiry 4 (Retransmission 4)
    clock.on_tick(24000)
    assert getattr(ctx, "t3550_retransmission_count", 0) == 4
    assert len(retransmissions) == 4
    assert not getattr(ctx, "t3550_aborted", False)

    # T = 30000 ms: Expiry 5 -> Abort procedure (TS 24.501 §5.5.1.2.7)
    clock.on_tick(30000)
    assert getattr(ctx, "t3550_retransmission_count", 0) == 5
    assert len(retransmissions) == 4  # No 5th retransmission
    assert getattr(ctx, "t3550_aborted", False) is True
    assert ctx.state == "5GMM-DEREGISTERED"


def test_2_t3560_retransmission_and_expiry_abort():
    """Test 2: Timer T3560 (6s) retransmits Security Mode Command 4 times, then aborts on 5th expiry."""
    clock = LocalClock(timeout_s=100.0)
    clock.on_tick(0)

    smc_retransmissions: List[bytes] = []

    def send_nas_cb(pdu: bytes) -> None:
        smc_retransmissions.append(pdu)

    auth_ctrl = AmfAuthController(clock=clock, t3560_ms=6000)

    ctx = AmfUeContext(amf_ue_ngap_id=2, ran_ue_ngap_id=2)
    ctx.supi = "imsi-001010000000002"
    ctx.smc_pending = True
    ctx.last_auth_request_nas = b"\x7e\x03\x00\x00\x00\x00\x5d\x00"
    ctx.send_nas_callback = send_nas_cb
    auth_ctrl._active_ue_auth[ctx.amf_ue_ngap_id] = ctx

    # Start T3560
    auth_ctrl._start_t3560(ctx)
    assert ctx.t3560_handle is not None

    # T = 6000 ms: Expiry 1
    clock.on_tick(6000)
    assert ctx.t3560_count == 1
    assert len(smc_retransmissions) == 1

    # T = 12000 ms: Expiry 2
    clock.on_tick(12000)
    assert ctx.t3560_count == 2
    assert len(smc_retransmissions) == 2

    # T = 18000 ms: Expiry 3
    clock.on_tick(18000)
    assert ctx.t3560_count == 3
    assert len(smc_retransmissions) == 3

    # T = 24000 ms: Expiry 4
    clock.on_tick(24000)
    assert ctx.t3560_count == 4
    assert len(smc_retransmissions) == 4
    assert not getattr(ctx, "t3560_aborted", False)

    # T = 30000 ms: Expiry 5 -> Abort procedure (TS 24.501 §5.4.1.5)
    clock.on_tick(30000)
    assert ctx.t3560_count == 5
    assert len(smc_retransmissions) == 4  # No 5th retransmission
    assert getattr(ctx, "t3560_aborted", False) is True
    assert ctx.smc_pending is False
    assert ctx.state == "5GMM-DEREGISTERED"


def test_3_t3510_ue_retransmission_attempt_counter():
    """Test 3: UE Timer T3510 (15s) retransmits Registration Request up to 5 attempts, then aborts."""
    clock = LocalClock(timeout_s=100.0)
    clock.on_tick(0)
    ue_air = AirClientStub("ue1")

    ue = UeRrcConnController(ue_id="ue1", pci=1, clock=clock, air_client=ue_air)
    usim = Usim(k=bytes(16), opc=bytes(16), supi="imsi-001010000000003")
    ue.nas = UeNas(usim=usim, clock=clock, ue_id=1, mcc="001", mnc="01")
    ue.state = STATE_RRC_CONNECTED
    ue.c_rnti = 0x3510
    ue.srb1_pdcp = PdcpEntity(rb_id=1, is_srb=True, entity_side="ue")

    # Start connection / transmit RRCSetupComplete with Registration Request
    ue.send_rrc_setup_complete(tx_id=1)
    assert ue.registration_attempt_counter == 1
    assert ue._t3510_timer_handle is not None

    initial_sent_count = len(ue_air.sent)

    # T = 15000 ms: 1st expiry -> Retransmission 1 (Attempt 2)
    clock.on_tick(15000)
    assert ue.registration_attempt_counter == 2
    assert len(ue_air.sent) == initial_sent_count + 1

    # T = 30000 ms: 2nd expiry -> Retransmission 2 (Attempt 3)
    clock.on_tick(30000)
    assert ue.registration_attempt_counter == 3
    assert len(ue_air.sent) == initial_sent_count + 2

    # T = 45000 ms: 3rd expiry -> Retransmission 3 (Attempt 4)
    clock.on_tick(45000)
    assert ue.registration_attempt_counter == 4
    assert len(ue_air.sent) == initial_sent_count + 3

    # T = 60000 ms: 4th expiry -> Retransmission 4 (Attempt 5)
    clock.on_tick(60000)
    assert ue.registration_attempt_counter == 5
    assert len(ue_air.sent) == initial_sent_count + 4

    # T = 75000 ms: 5th expiry -> Attempt counter reached 5 -> Abort (TS 24.501 §5.5.1.2.6)
    clock.on_tick(75000)
    assert ue.registration_attempt_counter == 5
    assert len(ue_air.sent) == initial_sent_count + 4  # Stopped retransmitting
    assert ue.state == STATE_RRC_IDLE
    assert ue.nas.state == "5GMM-DEREGISTERED"
    assert ue.nas.substate == "ATTEMPTING-REGISTRATION"


def test_4_t3512_periodic_registration_no_retransmission():
    """Test 4: Timer T3512 triggers Periodic Registration updating on expiry without standalone retransmissions."""
    clock = LocalClock(timeout_s=100.0)
    clock.on_tick(0)
    usim = Usim(k=bytes(16), opc=bytes(16), supi="imsi-001010000000004")

    sent_ul_nas: List[bytes] = []

    def ul_nas_cb(pdu: bytes) -> None:
        sent_ul_nas.append(pdu)

    ue_nas = UeNas(usim=usim, clock=clock, ue_id=4, t3512_ms=54 * 60 * 1000, send_ul_nas=ul_nas_cb)
    ue_nas.state = "5GMM-REGISTERED"

    # Start T3512 (54 minutes = 3,240,000 ms)
    ue_nas._start_t3512()
    assert ue_nas.t3512_handle is not None

    # Advance clock to expiry
    clock.on_tick(54 * 60 * 1000)

    # Periodic Registration Request triggered
    assert len(sent_ul_nas) == 1
    decoded = decode_registration_request(sent_ul_nas[0])
    assert decoded.get("reg_type", decoded.get("registration_type")) == 3  # Periodic registration updating
    assert ue_nas.t3512_handle is None  # T3512 does not retransmit itself


def test_5_t3517_service_request_abort_no_retransmission():
    """Test 5: Timer T3517 (15s) aborts Service Request procedure immediately on first expiry (TS 24.501 §5.6.1.5)."""
    clock = LocalClock(timeout_s=100.0)
    clock.on_tick(0)
    ue_air = AirClientStub("ue5")

    ue = UeRrcConnController(ue_id="ue5", pci=1, clock=clock, air_client=ue_air)
    ue.state = STATE_RRC_CONNECTED
    ue.c_rnti = 0x3517
    ue.establishment_cause = "mt-Access"

    # Transmit RRCSetupComplete with Service Request
    ue.send_rrc_setup_complete(tx_id=1)
    assert ue._t3517_timer_handle is not None
    assert ue.service_request_aborted is False

    initial_sent_count = len(ue_air.sent)

    # Advance clock by 15000 ms to expire T3517
    clock.on_tick(15000)

    assert ue._t3517_timer_handle is None
    assert ue.service_request_aborted is True
    # TS 24.501 §5.6.1.5: No retransmission for Service Request
    assert len(ue_air.sent) == initial_sent_count
