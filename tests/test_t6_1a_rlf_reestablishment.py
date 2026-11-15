"""Tests for Task T6.1a: Radio Link Failure (RLF) Detection (N310, T310) and RRC Re-establishment.

References:
- 3GPP TS 38.331 §5.3.7: RRC connection re-establishment (RRCReestablishmentRequest, RRCReestablishment, RRCReestablishmentComplete).
- 3GPP TS 38.331 §5.3.10: Radio link failure related actions (N310, T310, N311).
- 3GPP TS 38.133: Requirements for support of radio resource management (out-of-sync / in-sync evaluations).
- 3GPP TS 33.501 §6.8.2 & Annex A.11: Key derivation for RRC connection re-establishment (horizontal derivation K_gNB*).
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional
import pytest

from emu5g.common.simclock import LocalClock
from emu5g.common.trace import make_trace_event
from emu5g.crypto.kdf import (
    derive_k_gnb_star,
    derive_k_rrc_enc,
    derive_k_rrc_int,
    derive_k_up_enc,
    derive_k_up_int,
)
from emu5g.gnb.rrc_conn import GnbRrcConnController
from emu5g.protocols.pdcp import PdcpEntity
from emu5g.rrc.nr_rrc_ccch import (
    decode_rrc_reestablishment_request,
    encode_rrc_reestablishment_request,
)
from emu5g.rrc.nr_rrc_dcch import (
    compute_short_mac_i,
    decode_rrc_reestablishment,
    decode_rrc_reestablishment_complete,
    encode_rrc_reestablishment,
    encode_rrc_reestablishment_complete,
    verify_short_mac_i,
)
from emu5g.ue.rrc_conn import (
    STATE_RRC_CONNECTED,
    STATE_RRC_IDLE,
    STATE_WAIT_MSG4,
    STATE_WAIT_RAR,
    UeRrcConnController,
)
from emu5g.web.inspector import ProcedureClassifier


class AirClientStub:
    """In-memory test AirClient for deterministic RRC testing."""

    def __init__(self, entity_id: str) -> None:
        self.entity_id = entity_id
        self.sent: List[Dict[str, Any]] = []
        self.on_message_callback = None
        self.sock = object()  # non-None to indicate connected

    def send(self, msg: Dict[str, Any]) -> None:
        self.sent.append(msg)


def test_1_n310_counter_threshold_starts_t310():
    """Test 1: N310 counter threshold (20) triggers T310 countdown (TS 38.331 §5.3.10)."""
    clock = LocalClock(timeout_s=100.0)
    clock.on_tick(0)
    ue_air = AirClientStub("ue1")
    ue = UeRrcConnController(ue_id="ue1", pci=1, clock=clock, air_client=ue_air)
    ue.state = STATE_RRC_CONNECTED
    ue.c_rnti = 0x1234

    assert ue.n310_counter == 0
    assert ue._t310_timer_handle is None
    assert not ue.rlf_declared

    # 1. Send 19 out-of-sync indications -> counter advances, T310 not running yet
    for i in range(1, 20):
        ue.handle_out_of_sync()
        assert ue.n310_counter == i
        assert ue._t310_timer_handle is None
        assert not ue.rlf_declared

    # 2. 20th indication reaches N310 threshold (20) -> T310 starts
    ue.handle_out_of_sync()
    assert ue.n310_counter == 20
    assert ue._t310_timer_handle is not None
    assert not ue.rlf_declared

    # 3. Additional out-of-sync calls while T310 is running do not alter running timer
    old_handle = ue._t310_timer_handle
    ue.handle_out_of_sync()
    assert ue._t310_timer_handle is old_handle


def test_2_in_sync_indication_stops_t310_and_resets_n310():
    """Test 2: N311 in-sync indication stops T310 timer and resets N310 counter."""
    clock = LocalClock(timeout_s=100.0)
    clock.on_tick(0)
    ue_air = AirClientStub("ue1")
    ue = UeRrcConnController(ue_id="ue1", pci=1, clock=clock, air_client=ue_air)
    ue.state = STATE_RRC_CONNECTED
    ue.c_rnti = 0x1234

    # Trigger T310
    for _ in range(20):
        ue.handle_out_of_sync()
    assert ue._t310_timer_handle is not None

    # Advance virtual time by 500 ms (T310 not yet expired)
    clock.on_tick(500)
    assert not ue.rlf_declared

    # PHY delivers in-sync indication (N311=1)
    ue.handle_in_sync()

    # T310 must be cancelled and N310 reset to 0
    assert ue._t310_timer_handle is None
    assert ue.n310_counter == 0
    assert not ue.rlf_declared

    # Advance virtual time past the original 2000 ms -> no RLF
    clock.on_tick(3000)
    assert not ue.rlf_declared
    assert ue.state == STATE_RRC_CONNECTED


def test_3_t310_expiration_declares_rlf_and_sends_reestablishment_request():
    """Test 3: T310 expiry declares RLF and generates RRCReestablishmentRequest with shortMAC-I."""
    clock = LocalClock(timeout_s=100.0)
    clock.on_tick(0)
    ue_air = AirClientStub("ue1")
    events: List[Dict[str, Any]] = []
    ue = UeRrcConnController(
        ue_id="ue1",
        pci=1,
        clock=clock,
        air_client=ue_air,
        trace_callback=lambda ev: events.append(ev),
    )
    ue.state = STATE_RRC_CONNECTED
    ue.c_rnti = 0x2468
    ue.k_gnb = b"\x44" * 32
    ue.k_rrc_int = derive_k_rrc_int(ue.k_gnb)

    # 1. Trigger T310
    for _ in range(20):
        ue.handle_out_of_sync()
    assert ue._t310_timer_handle is not None

    # 2. Advance clock by 2000 ms to expire T310
    clock.on_tick(2000)

    # RLF must be declared
    assert ue.rlf_declared
    assert ue.rlf_count == 1
    assert ue.state in (STATE_WAIT_RAR, STATE_WAIT_MSG4)
    assert ue.msg3_bytes is not None

    # 3. Decode and verify RRCReestablishmentRequest PDU
    decoded = decode_rrc_reestablishment_request(ue.msg3_bytes)
    assert decoded["message_type"] == "rrcReestablishmentRequest"
    assert decoded["c_rnti"] == 0x2468
    assert decoded["phys_cell_id"] == 1
    assert decoded["reestablishment_cause"] == "otherFailure"

    # Verify shortMAC-I
    expected_short_mac = compute_short_mac_i(
        k_rrc_int=ue.k_rrc_int,
        pci=1,
        cell_id=1,
        c_rnti=0x2468,
    )
    assert decoded["short_mac_i"] == expected_short_mac
    assert verify_short_mac_i(ue.k_rrc_int, 1, 1, 0x2468, decoded["short_mac_i"])

    # Verify trace events recorded RLF and RRCReestablishmentRequest
    event_names = [ev.get("name") for ev in events]
    assert "T310_START" in event_names
    assert "RadioLinkFailure" in event_names
    assert "RRCReestablishmentRequest" in event_names


def test_4_e2e_rrc_reestablishment_full_procedure_recovery():
    """Test 4: Full E2E RLF detection, RRC Re-establishment, key derivation, and trace classification."""
    clock = LocalClock(timeout_s=100.0)
    clock.on_tick(0)
    gnb_air = AirClientStub("gnb1")
    ue_air = AirClientStub("ue1")
    trace_events: List[Dict[str, Any]] = []

    def trace_cb(ev: Dict[str, Any]) -> None:
        trace_events.append(ev)

    gnb = GnbRrcConnController(
        cell_id=1,
        pci=1,
        clock=clock,
        air_client=gnb_air,
        trace_callback=trace_cb,
    )
    ue = UeRrcConnController(
        ue_id="ue1",
        pci=1,
        clock=clock,
        air_client=ue_air,
        trace_callback=trace_cb,
    )

    # Setup initial connected state with AS security active
    old_c_rnti = 0x5101
    initial_k_gnb = b"\x55" * 32
    initial_k_rrc_int = derive_k_rrc_int(initial_k_gnb)
    initial_k_rrc_enc = derive_k_rrc_enc(initial_k_gnb)

    srb1_gnb = PdcpEntity(rb_id=1, is_srb=True, entity_side="gnb")
    srb1_gnb.set_security(key_int=initial_k_rrc_int, key_enc=initial_k_rrc_enc, enable_integrity=True, enable_ciphering=True)
    gnb.ue_contexts[old_c_rnti] = {
        "c_rnti": old_c_rnti,
        "tc_rnti": old_c_rnti,
        "ue_id": "ue1",
        "srb1_pdcp": srb1_gnb,
        "k_gnb": initial_k_gnb,
        "k_rrc_int": initial_k_rrc_int,
        "k_rrc_enc": initial_k_rrc_enc,
        "state": "RRC_CONNECTED",
        "as_security_active": True,
        "ncc": 0,
    }

    srb1_ue = PdcpEntity(rb_id=1, is_srb=True, entity_side="ue")
    srb1_ue.set_security(key_int=initial_k_rrc_int, key_enc=initial_k_rrc_enc, enable_integrity=True, enable_ciphering=True)
    ue.c_rnti = old_c_rnti
    ue.srb1_pdcp = srb1_ue
    ue.k_gnb = initial_k_gnb
    ue.k_rrc_int = initial_k_rrc_int
    ue.k_rrc_enc = initial_k_rrc_enc
    ue.as_security_active = True
    ue.state = STATE_RRC_CONNECTED

    # 1. Radio link degradation: 20 out-of-sync indications
    for _ in range(20):
        ue.handle_out_of_sync()
    assert ue._t310_timer_handle is not None

    # 2. T310 expires after 2000 ms -> UE declares RLF and initiates re-establishment
    clock.on_tick(2000)
    assert ue.rlf_declared
    assert ue.state in (STATE_WAIT_RAR, STATE_WAIT_MSG4)

    # 3. Deliver Msg2 (RAR) to UE RACH controller
    new_tc_rnti = 0x5102
    rar = {
        "msg_type": "RAR_MSG2",
        "cell_id": 1,
        "pci": 1,
        "tc_rnti": new_tc_rnti,
        "slot": 0,
        "ra_rnti": 1,
    }
    ue.handle_incoming_message(rar)
    assert ue.state == STATE_WAIT_MSG4

    # UE transmits Msg3 (RRCReestablishmentRequest) via air_client
    assert len(ue_air.sent) >= 1
    msg3 = ue_air.sent[-1]
    assert msg3["msg_type"] == "MSG3_RRC_SETUP_REQ"
    assert msg3["tc_rnti"] == new_tc_rnti

    # 4. gNB processes Msg3
    msg4 = gnb.handle_msg3(msg3)
    assert msg4 is not None
    assert msg4["msg_type"] == "MSG4_RRC_REESTABLISHMENT"

    # gNB updated keys
    assert gnb.ue_contexts[new_tc_rnti]["ncc"] == 1
    new_k_gnb_gnb = gnb.ue_contexts[new_tc_rnti]["k_gnb"]
    assert new_k_gnb_gnb != initial_k_gnb

    # 5. Deliver Msg4 to UE
    ue.handle_incoming_message(msg4)

    # UE transitions back to RRC_CONNECTED with new C-RNTI
    assert ue.state == STATE_RRC_CONNECTED
    assert ue.c_rnti == new_tc_rnti
    assert not ue.rlf_declared
    assert ue.k_gnb == new_k_gnb_gnb

    # 6. Deliver RRCReestablishmentComplete from UE to gNB
    assert len(ue_air.sent) >= 2
    rec_msg = ue_air.sent[-1]
    assert rec_msg["msg_type"] == "UL_DCCH_MESSAGE"
    assert rec_msg["c_rnti"] == new_tc_rnti

    gnb_res = gnb.handle_ul_dcch(rec_msg)
    assert gnb_res is not None
    assert gnb_res["status"] == "OK"
    assert gnb_res["message_type"] == "rrcReestablishmentComplete"
    assert gnb.ue_contexts[new_tc_rnti]["reestablishment_completed"]

    # 7. Feed trace events into ProcedureClassifier
    classifier = ProcedureClassifier()
    procedures = classifier.classify_events(trace_events)
    reestab_procs = [p for p in procedures if p.name == "RRC Re-establishment"]
    assert len(reestab_procs) >= 1
    p = reestab_procs[0]
    msg_names = [ev.get("name") for ev in p.events]
    assert "RadioLinkFailure" in msg_names
    assert "RRCReestablishment" in msg_names
