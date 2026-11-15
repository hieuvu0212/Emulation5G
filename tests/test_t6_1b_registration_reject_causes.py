"""Tests for Task T6.1b: Registration Reject with 3GPP Standard Causes.

References:
- 3GPP TS 24.501 §5.5.1.2.5: Initial registration not accepted by the network.
- 3GPP TS 24.501 §5.5.1.3.5: Abnormal cases on the network side (Reject causes).
- 3GPP TS 24.501 §8.2.9: REGISTRATION REJECT message content.
- 3GPP TS 24.501 §9.11.3.24: 5GMM cause values:
    #3  Illegal UE
    #7  5GS services not allowed
    #11 PLMN not allowed
    #27 N1 mode not allowed
"""

from __future__ import annotations

import asyncio
from typing import Any, Dict, List
import pytest

from emu5g.amf.auth import AmfAuthController
from emu5g.amf.ue_ctx import AmfUeContext
from emu5g.common.simclock import LocalClock
from emu5g.common.trace import make_trace_event
from emu5g.nas.fgmm import (
    CAUSE_ILLEGAL_UE,
    CAUSE_5GS_SERVICES_NOT_ALLOWED,
    CAUSE_PLMN_NOT_ALLOWED,
    CAUSE_N1_MODE_NOT_ALLOWED,
    build_registration_reject,
    decode_registration_reject,
)
from emu5g.ue.nas import UeNas
from emu5g.ue.usim import Usim
from emu5g.web.inspector import ProcedureClassifier


def test_1_registration_reject_cause_3_illegal_ue():
    """Test 1: Cause #3 (Illegal UE) -> state=5GMM-DEREGISTERED, substate=NO-SUPI-OR-USIM, USIM marked invalid."""
    clock = LocalClock(timeout_s=100.0)
    clock.on_tick(0)
    usim = Usim(k=bytes(16), opc=bytes(16), supi="imsi-001010000000001")
    assert usim.is_valid is True

    ue_nas = UeNas(usim=usim, clock=clock, ue_id=1, mcc="001", mnc="01")
    ue_nas.state = "5GMM-REGISTERED"

    rej_bytes = build_registration_reject(cause=CAUSE_ILLEGAL_UE)
    decoded = decode_registration_reject(rej_bytes)
    assert decoded["msg_type"] == 0x44
    assert decoded["cause"] == 3

    ue_nas.handle_dl_nas(rej_bytes)

    assert ue_nas.state == "5GMM-DEREGISTERED"
    assert ue_nas.substate == "NO-SUPI-OR-USIM"
    assert ue_nas.last_registration_reject_cause == 3
    assert usim.is_valid is False


def test_2_registration_reject_cause_7_5gs_services_not_allowed():
    """Test 2: Cause #7 (5GS services not allowed) -> state=5GMM-DEREGISTERED, substate=NO-SUPI-OR-USIM, 5GS barred."""
    clock = LocalClock(timeout_s=100.0)
    clock.on_tick(0)
    usim = Usim(k=bytes(16), opc=bytes(16), supi="imsi-001010000000002")

    ue_nas = UeNas(usim=usim, clock=clock, ue_id=2, mcc="001", mnc="01")
    ue_nas.state = "5GMM-REGISTERED"
    assert ue_nas.fivegs_allowed is True

    rej_bytes = build_registration_reject(cause=CAUSE_5GS_SERVICES_NOT_ALLOWED)
    decoded = decode_registration_reject(rej_bytes)
    assert decoded["cause"] == 7

    ue_nas.handle_dl_nas(rej_bytes)

    assert ue_nas.state == "5GMM-DEREGISTERED"
    assert ue_nas.substate == "NO-SUPI-OR-USIM"
    assert ue_nas.last_registration_reject_cause == 7
    assert ue_nas.fivegs_allowed is False


def test_3_registration_reject_cause_11_plmn_not_allowed():
    """Test 3: Cause #11 (PLMN not allowed) -> state=5GMM-DEREGISTERED, substate=PLMN-SEARCH, PLMN added to forbidden list."""
    clock = LocalClock(timeout_s=100.0)
    clock.on_tick(0)
    usim = Usim(k=bytes(16), opc=bytes(16), supi="imsi-001010000000003")

    ue_nas = UeNas(usim=usim, clock=clock, ue_id=3, mcc="001", mnc="01")
    ue_nas.state = "5GMM-REGISTERED"
    assert len(ue_nas.forbidden_plmns) == 0

    rej_bytes = build_registration_reject(cause=CAUSE_PLMN_NOT_ALLOWED)
    decoded = decode_registration_reject(rej_bytes)
    assert decoded["cause"] == 11

    ue_nas.handle_dl_nas(rej_bytes)

    assert ue_nas.state == "5GMM-DEREGISTERED"
    assert ue_nas.substate == "PLMN-SEARCH"
    assert ue_nas.last_registration_reject_cause == 11
    assert "00101" in ue_nas.forbidden_plmns


def test_4_registration_reject_cause_27_n1_mode_not_allowed_and_procedure_inspector():
    """Test 4: Cause #27 (N1 mode not allowed) and end-to-end ProcedureClassifier verification."""
    clock = LocalClock(timeout_s=100.0)
    clock.on_tick(0)
    usim = Usim(k=bytes(16), opc=bytes(16), supi="imsi-001010000000004")

    events: List[Dict[str, Any]] = []

    def trace_cb(ev: Dict[str, Any]) -> None:
        events.append(ev)

    ue_nas = UeNas(
        usim=usim,
        clock=clock,
        ue_id=4,
        mcc="001",
        mnc="01",
        trace_callback=trace_cb,
    )
    assert ue_nas.n1_mode_disabled is False

    rej_bytes = build_registration_reject(cause=CAUSE_N1_MODE_NOT_ALLOWED)
    decoded = decode_registration_reject(rej_bytes)
    assert decoded["cause"] == 27

    ue_nas.handle_dl_nas(rej_bytes)

    assert ue_nas.state == "5GMM-DEREGISTERED"
    assert ue_nas.substate == "N1-MODE-DISABLED"
    assert ue_nas.n1_mode_disabled is True
    assert ue_nas.last_registration_reject_cause == 27

    # E2E AMF rejection flow
    amf_auth = AmfAuthController(clock=clock, trace_callback=trace_cb, ausf_url="http://127.0.0.1:8000")
    amf_auth.reject_cause = CACHE_N1 = CAUSE_N1_MODE_NOT_ALLOWED

    sent_nas_to_ue: List[bytes] = []

    def send_nas_cb(b: bytes) -> None:
        sent_nas_to_ue.append(b)

    ctx = AmfUeContext(amf_ue_ngap_id=100, ran_ue_ngap_id=1)
    ctx.supi = "imsi-001010000000004"

    # Simulate AMF triggering registration reject
    asyncio.run(amf_auth.initiate_aka(
        ctx=ctx,
        send_nas_callback=send_nas_cb,
    ))

    assert len(sent_nas_to_ue) == 1
    dec_rej = decode_registration_reject(sent_nas_to_ue[0])
    assert dec_rej["cause"] == CAUSE_N1_MODE_NOT_ALLOWED
    assert ctx.state == "5GMM-DEREGISTERED"

    # Feed events into ProcedureClassifier
    # Create minimal procedure: RegistrationRequest -> Registration reject
    sample_trace = [
        make_trace_event(
            run_id="run1",
            ts_sim_ms=10,
            src="UE#4",
            dst="AMF",
            iface="N1",
            proto="nas-5gs",
            name="Registration Request",
            kind="msg",
        ),
        make_trace_event(
            run_id="run1",
            ts_sim_ms=20,
            src="AMF",
            dst="UE#4",
            iface="N1",
            proto="nas-5gs",
            name="Registration reject",
            kind="msg",
        ),
    ]

    classifier = ProcedureClassifier()
    procs = classifier.classify_events(sample_trace)
    assert len(procs) == 1
    p = procs[0]
    assert p.name == "Initial Registration"
    assert p.events[0]["name"] == "Registration Request"
    assert p.events[-1]["name"] == "Registration reject"
