"""Task T6.2b: Deregistration Procedures (TS 24.501 §5.5.2 and TS 23.502 §4.2.2.3).

Tests:
1. Codecs & Presence Rules for UE-originating and UE-terminated Deregistration messages.
2. Scenario 1 (UE-initiated Switch-off): UE sends Deregistration Request (switch-off=1),
   AMF deallocates immediately without sending Deregistration Accept (TS 24.501 §5.5.2.2.3),
   no T3521 started.
3. Scenario 2 (UE-initiated Normal): UE sends Deregistration Request (switch-off=0),
   starts T3521 (15s), AMF sends Deregistration Accept, UE cancels T3521 and transitions
   to 5GMM-DEREGISTERED.
4. Scenario 3 (Network-initiated): AMF sends Deregistration Request (UE terminated) with
   5GMM Cause #7, starts T3522 (6s); UE transitions to 5GMM-DEREGISTERED, marks USIM invalid,
   sends Deregistration Accept; AMF cancels T3522.
5. Procedure Inspector integration: Trace events clustered into "Deregistration" procedure.
"""

import asyncio
from typing import Any, Dict, List, Optional
import pytest

from emu5g.amf.n2 import AmfN2Server
from emu5g.amf.ue_ctx import AmfUeContext
from emu5g.common.simclock import LocalClock
from emu5g.common.trace import make_trace_event
from emu5g.nas.fgmm import (
    MSG_DEREGISTRATION_ACCEPT_UE_ORIGINATING,
    MSG_DEREGISTRATION_ACCEPT_UE_TERMINATED,
    MSG_DEREGISTRATION_REQUEST_UE_ORIGINATING,
    MSG_DEREGISTRATION_REQUEST_UE_TERMINATED,
    encode_deregistration_accept_ue_originating,
    decode_deregistration_accept_ue_originating,
    encode_deregistration_accept_ue_terminated,
    decode_deregistration_accept_ue_terminated,
    encode_deregistration_request_ue_originating,
    decode_deregistration_request_ue_originating,
    encode_deregistration_request_ue_terminated,
    decode_deregistration_request_ue_terminated,
)
from emu5g.ue.nas import UeNas
from emu5g.ue.rrc_conn import UeRrcConnController
from emu5g.ue.usim import Usim
from emu5g.web.inspector import ProcedureClassifier


def test_1_deregistration_codecs_and_presence_rules():
    """Test 1: Encoding and decoding of all 4 Deregistration NAS PDUs."""
    # 1. MO Deregistration Request (Switch-off = True)
    mo_req_sw = encode_deregistration_request_ue_originating(
        switch_off=True,
        ng_ksi=7,
        access_type=1,
        s_tmsi=0x004112345678,
    )
    assert len(mo_req_sw) >= 4
    dec_mo_sw = decode_deregistration_request_ue_originating(mo_req_sw)
    assert dec_mo_sw["msg_type"] == MSG_DEREGISTRATION_REQUEST_UE_ORIGINATING
    assert dec_mo_sw["switch_off"] is True
    assert dec_mo_sw["ng_ksi"] == 7
    assert dec_mo_sw["access_type"] == 1

    # 2. MO Deregistration Request (Switch-off = False, normal)
    mo_req_norm = encode_deregistration_request_ue_originating(
        switch_off=False,
        ng_ksi=2,
        access_type=1,
        s_tmsi=0x004112345678,
    )
    dec_mo_norm = decode_deregistration_request_ue_originating(mo_req_norm)
    assert dec_mo_norm["switch_off"] is False
    assert dec_mo_norm["ng_ksi"] == 2

    # 3. MO Deregistration Accept
    mo_acc = encode_deregistration_accept_ue_originating()
    assert mo_acc == bytes.fromhex("7e0046")
    dec_mo_acc = decode_deregistration_accept_ue_originating(mo_acc)
    assert dec_mo_acc["msg_type"] == MSG_DEREGISTRATION_ACCEPT_UE_ORIGINATING

    # 4. MT Deregistration Request (with 5GMM Cause)
    mt_req_cause = encode_deregistration_request_ue_terminated(
        cause=7,
        re_registration_required=True,
        access_type=1,
    )
    dec_mt_cause = decode_deregistration_request_ue_terminated(mt_req_cause)
    assert dec_mt_cause["msg_type"] == MSG_DEREGISTRATION_REQUEST_UE_TERMINATED
    assert dec_mt_cause["cause"] == 7
    assert dec_mt_cause["re_registration_required"] is True
    assert dec_mt_cause["access_type"] == 1

    # 5. MT Deregistration Request (without Cause)
    mt_req_nocause = encode_deregistration_request_ue_terminated(
        cause=None,
        re_registration_required=False,
        access_type=1,
    )
    dec_mt_nocause = decode_deregistration_request_ue_terminated(mt_req_nocause)
    assert dec_mt_nocause["cause"] is None
    assert dec_mt_nocause["re_registration_required"] is False

    # 6. MT Deregistration Accept
    mt_acc = encode_deregistration_accept_ue_terminated()
    assert mt_acc == bytes.fromhex("7e0048")
    dec_mt_acc = decode_deregistration_accept_ue_terminated(mt_acc)
    assert dec_mt_acc["msg_type"] == MSG_DEREGISTRATION_ACCEPT_UE_TERMINATED


def test_2_scenario_1_ue_initiated_switch_off_no_accept():
    """Test 2: Scenario 1 - UE switch-off deregistration:

    - UE sends Deregistration Request (switch-off=1).
    - Timer T3521 is NOT started (TS 24.501 §5.5.2.2.2).
    - UE transitions to 5GMM-DEREGISTERED immediately.
    - AMF receives request, deallocates context, and does NOT send Accept (TS 24.501 §5.5.2.2.3).
    """
    clock = LocalClock(timeout_s=100.0)
    clock.on_tick(0)
    usim = Usim(k=bytes(16), opc=bytes(16), supi="imsi-001010000000001")

    ul_dispatched: List[bytes] = []
    ue = UeNas(usim=usim, clock=clock, ue_id=1, send_ul_nas=ul_dispatched.append)
    ue.state = "5GMM-REGISTERED"
    ue.fiveg_guti = {"5g_s_tmsi": 0x004112345678}

    # UE executes switch-off deregistration
    req_pdu = ue.initiate_deregistration(switch_off=True)
    assert ue.state == "5GMM-DEREGISTERED"
    assert ue.t3521_handle is None  # T3521 shall NOT be started on switch-off

    assert len(ul_dispatched) == 1
    dec_req = decode_deregistration_request_ue_originating(ul_dispatched[0])
    assert dec_req["switch_off"] is True

    # AMF processes request
    amf = AmfN2Server(clock=clock)
    ctx = AmfUeContext(amf_ue_ngap_id=1, ran_ue_ngap_id=10)
    ctx.state = "5GMM-REGISTERED"
    amf.ue_contexts[1] = ctx

    rel_cmds_sent: List[Any] = []
    dl_nas_sent: List[bytes] = []

    async def mock_send_ue_context_release_command(*args, **kwargs):
        rel_cmds_sent.append(kwargs)

    async def mock_send_downlink_nas_transport(*args, **kwargs):
        dl_nas_sent.append(kwargs.get("nas_pdu", b""))

    amf.send_ue_context_release_command = mock_send_ue_context_release_command
    amf.send_downlink_nas_transport = mock_send_downlink_nas_transport

    # Dispatch to AMF
    asyncio.run(amf._handle_deregistration_request(ctx, ul_dispatched[0], gnb_id=1))

    assert ctx.state == "5GMM-DEREGISTERED"
    # Pitfall check: AMF MUST NOT send Deregistration Accept on switch-off
    assert len(dl_nas_sent) == 0, "AMF must NOT send Deregistration Accept when switch-off=1"
    # AMF initiates context release
    assert len(rel_cmds_sent) == 1
    assert rel_cmds_sent[0].get("cause") == ("nas", "deregister")


def test_3_scenario_2_ue_initiated_normal_with_accept_and_t3521():
    """Test 3: Scenario 2 - UE normal deregistration:

    - UE sends Deregistration Request (switch-off=0).
    - UE starts timer T3521 (15s, TS 24.501 §10.2).
    - UE state transitions to 5GMM-DEREGISTERED-INITIATED.
    - AMF receives request, responds with Deregistration Accept.
    - UE receives Accept, cancels T3521, transitions to 5GMM-DEREGISTERED.
    - Also verifies T3521 expiry fallback when Accept is dropped.
    """
    clock = LocalClock(timeout_s=100.0)
    clock.on_tick(0)
    usim = Usim(k=bytes(16), opc=bytes(16), supi="imsi-001010000000002")

    ul_dispatched: List[bytes] = []
    ue = UeNas(usim=usim, clock=clock, ue_id=2, send_ul_nas=ul_dispatched.append)
    ue.state = "5GMM-REGISTERED"
    ue.fiveg_guti = {"5g_s_tmsi": 0x004112345678}

    # Normal deregistration
    req_pdu = ue.initiate_deregistration(switch_off=False)
    assert ue.state == "5GMM-DEREGISTERED-INITIATED"
    assert ue.t3521_handle is not None  # T3521 running

    # AMF handles request and generates Accept
    amf = AmfN2Server(clock=clock)
    ctx = AmfUeContext(amf_ue_ngap_id=2, ran_ue_ngap_id=20)
    ctx.state = "5GMM-REGISTERED"
    amf.ue_contexts[2] = ctx

    dl_nas_sent: List[bytes] = []

    async def mock_send_downlink_nas_transport(*args, **kwargs):
        dl_nas_sent.append(kwargs.get("nas_pdu", b""))

    async def mock_send_rel(*args, **kwargs):
        pass

    amf.send_downlink_nas_transport = mock_send_downlink_nas_transport
    amf.send_ue_context_release_command = mock_send_rel

    asyncio.run(amf._handle_deregistration_request(ctx, ul_dispatched[0], gnb_id=1))

    assert ctx.state == "5GMM-DEREGISTERED"
    assert len(dl_nas_sent) == 1
    dec_acc = decode_deregistration_accept_ue_originating(dl_nas_sent[0])
    assert dec_acc["msg_type"] == MSG_DEREGISTRATION_ACCEPT_UE_ORIGINATING

    # UE receives Accept
    ue.handle_dl_nas(dl_nas_sent[0])
    assert ue.state == "5GMM-DEREGISTERED"
    assert ue.t3521_handle is None  # T3521 successfully cancelled

    # --- Verify T3521 Expiry fallback when no Accept arrives ---
    ue2 = UeNas(usim=usim, clock=clock, ue_id=3, send_ul_nas=lambda p: None)
    ue2.state = "5GMM-REGISTERED"
    ue2.initiate_deregistration(switch_off=False)
    assert ue2.state == "5GMM-DEREGISTERED-INITIATED"
    assert ue2.t3521_handle is not None

    # Advance clock 15000 ms -> T3521 expires
    clock.on_tick(15000)
    assert ue2.state == "5GMM-DEREGISTERED"
    assert ue2.t3521_handle is None


def test_4_scenario_3_network_initiated_deregistration_and_t3522():
    """Test 4: Scenario 3 - Network-initiated deregistration:

    - AMF sends Deregistration Request (UE terminated) with Cause #7 (5GS services not allowed).
    - AMF starts timer T3522 (6s, TS 24.501 §10.2).
    - UE receives Request, marks USIM invalid, transitions to 5GMM-DEREGISTERED.
    - UE sends Deregistration Accept (UE terminated).
    - AMF receives Accept, cancels T3522.
    - Also verifies T3522 expiry fallback when Accept is lost.
    """
    clock = LocalClock(timeout_s=100.0)
    clock.on_tick(0)
    usim = Usim(k=bytes(16), opc=bytes(16), supi="imsi-001010000000003")
    assert usim.is_valid is True

    ue_ul_sent: List[bytes] = []
    ue = UeNas(usim=usim, clock=clock, ue_id=4, send_ul_nas=ue_ul_sent.append)
    ue.state = "5GMM-REGISTERED"

    amf = AmfN2Server(clock=clock)
    ctx = AmfUeContext(amf_ue_ngap_id=4, ran_ue_ngap_id=40)
    ctx.state = "5GMM-REGISTERED"
    amf.ue_contexts[4] = ctx

    dl_nas_sent: List[bytes] = []

    async def mock_send_downlink_nas_transport(*args, **kwargs):
        dl_nas_sent.append(kwargs.get("nas_pdu", b""))

    amf.send_downlink_nas_transport = mock_send_downlink_nas_transport

    # AMF sends network-initiated Deregistration Request
    asyncio.run(
        amf.send_network_deregistration_request(
            ctx=ctx,
            cause=7,
            re_registration_required=False,
            gnb_id=1,
        )
    )
    assert getattr(ctx, "t3522_handle", None) is not None  # T3522 running
    assert len(dl_nas_sent) == 1

    # UE processes MT Deregistration Request
    wire_acc = ue.handle_dl_nas(dl_nas_sent[0])
    assert ue.state == "5GMM-DEREGISTERED"
    assert ue.substate == "NO-SUPI-OR-USIM"
    assert usim.is_valid is False  # Invalidated per cause #7
    assert wire_acc is not None

    # AMF processes UE Accept
    amf._handle_deregistration_accept(ctx, wire_acc)
    assert ctx.state == "5GMM-DEREGISTERED"
    assert getattr(ctx, "t3522_handle", None) is None  # T3522 cancelled

    # --- Verify T3522 Expiry fallback ---
    ctx2 = AmfUeContext(amf_ue_ngap_id=5, ran_ue_ngap_id=50)
    ctx2.state = "5GMM-REGISTERED"
    amf.ue_contexts[5] = ctx2
    asyncio.run(
        amf.send_network_deregistration_request(
            ctx=ctx2,
            cause=11,  # PLMN not allowed
            re_registration_required=False,
        )
    )
    assert getattr(ctx2, "t3522_handle", None) is not None

    # Advance clock 6000 ms -> T3522 expires
    clock.on_tick(6000)
    assert getattr(ctx2, "t3522_handle", None) is None
    assert ctx2.state == "5GMM-DEREGISTERED"


def test_5_procedure_inspector_deregistration():
    """Test 5: Procedure Inspector clusters trace events into recognized 'Deregistration' procedure."""
    classifier = ProcedureClassifier()

    events = [
        make_trace_event(
            run_id="run_dereg",
            ts_sim_ms=100.0,
            src="UE#1",
            dst="AMF",
            iface="N1",
            proto="nas-5gs",
            name="Deregistration request (Normal)",
            kind="msg",
        ),
        make_trace_event(
            run_id="run_dereg",
            ts_sim_ms=120.0,
            src="AMF",
            dst="UE#1",
            iface="N1",
            proto="nas-5gs",
            name="Deregistration accept",
            kind="msg",
        ),
    ]

    procs = classifier.classify_events(events)
    assert len(procs) == 1
    proc = procs[0]
    assert proc.name == "Deregistration"
    assert proc.status == "SUCCESS"
    assert proc.start_time == 100.0
    assert proc.end_time == 120.0
    assert len(proc.events) == 2
