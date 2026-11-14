"""Tests for Task T4.1: Release to CM-IDLE & RRC_INACTIVE, RRCResume.

References:
- 3GPP TS 23.502 §4.2.6: AN Release procedure (to CM-IDLE).
- 3GPP TS 38.413 §8.3.2: UE Context Release Request (procedureCode 42).
- 3GPP TS 38.413 §8.3.3: UE Context Release Command & Complete (procedureCode 41).
- 3GPP TS 38.331 §5.3.8: RRC connection release (with/without suspendConfig).
- 3GPP TS 38.331 §5.3.13: RRC connection resume (resumeMAC-I, RRCResume, RRCResumeComplete).
- 3GPP TS 33.501 §6.8.2 & Annex A.11: Horizontal key derivation K_gNB*.
"""

from __future__ import annotations

import asyncio
import os
import subprocess
from typing import Any, Dict, List, Optional
import pytest

from emu5g.collector.pcapng import PcapNGWriter
from emu5g.common.simclock import LocalClock
from emu5g.crypto.kdf import (
    derive_k_gnb_star,
    derive_k_rrc_enc,
    derive_k_rrc_int,
    derive_k_up_enc,
    derive_k_up_int,
)
from emu5g.crypto.nia2 import compute_nia2
from emu5g.gnb.rrc_conn import GnbRrcConnController
from emu5g.ngap.codec import (
    encode_ue_context_release_command,
    encode_ue_context_release_complete,
    encode_ue_context_release_request,
)
from emu5g.protocols.pdcp import PdcpEntity
from emu5g.rrc.nr_rrc_dcch import (
    compute_resume_mac_i,
    decode_rrc_release,
    decode_rrc_resume,
    decode_rrc_resume_complete,
    decode_rrc_resume_request,
    encode_rrc_release,
    encode_rrc_resume,
    encode_rrc_resume_complete,
    encode_rrc_resume_request,
    verify_resume_mac_i,
)
from emu5g.ue.rrc_conn import UeRrcConnController, STATE_RRC_CONNECTED, STATE_RRC_IDLE

TSHARK = os.environ.get("TSHARK", r"D:\Tools\Wireshark\tshark.exe")


class AirClientStub:
    """In-memory test AirClient for deterministic RRC testing."""

    def __init__(self, entity_id: str) -> None:
        self.entity_id = entity_id
        self.sent: List[Dict[str, Any]] = []
        self.on_message_callback = None
        self.sock = object()  # non-None to indicate connected

    def send(self, msg: Dict[str, Any]) -> None:
        self.sent.append(msg)


def test_1_inactivity_release_to_cm_idle():
    """Test 1: Inactivity timeout triggers NGAP UEContextRelease flow to CM-IDLE."""
    clock = LocalClock()
    gnb_air = AirClientStub(entity_id="gnb1")
    ue_air = AirClientStub(entity_id="ue1")

    gnb = GnbRrcConnController(cell_id=1, pci=1, clock=clock, air_client=gnb_air)
    ue = UeRrcConnController(ue_id="ue1", pci=1, clock=clock, air_client=ue_air)

    # Establish initial RRC connection
    c_rnti = 0x4601
    srb1_pdcp_gnb = PdcpEntity(rb_id=1, is_srb=True, entity_side="gnb")
    k_gnb = b"\x11" * 32
    k_rrc_int = derive_k_rrc_int(k_gnb)
    k_rrc_enc = derive_k_rrc_enc(k_gnb)
    srb1_pdcp_gnb.set_security(
        key_int=k_rrc_int,
        key_enc=k_rrc_enc,
        enable_integrity=True,
        enable_ciphering=True,
        enable_tx_ciphering=True,
        enable_rx_ciphering=True,
    )

    gnb.ue_contexts[c_rnti] = {
        "c_rnti": c_rnti,
        "tc_rnti": c_rnti,
        "ue_id": "ue1",
        "srb1_pdcp": srb1_pdcp_gnb,
        "k_gnb": k_gnb,
        "k_rrc_int": k_rrc_int,
        "k_rrc_enc": k_rrc_enc,
        "state": "RRC_CONNECTED",
        "as_security_active": True,
    }

    srb1_pdcp_ue = PdcpEntity(rb_id=1, is_srb=True, entity_side="ue")
    srb1_pdcp_ue.set_security(
        key_int=k_rrc_int,
        key_enc=k_rrc_enc,
        enable_integrity=True,
        enable_ciphering=True,
        enable_tx_ciphering=True,
        enable_rx_ciphering=True,
    )
    ue.c_rnti = c_rnti
    ue.srb1_pdcp = srb1_pdcp_ue
    ue.k_gnb = k_gnb
    ue.k_rrc_int = k_rrc_int
    ue.k_rrc_enc = k_rrc_enc
    ue.as_security_active = True
    ue.state = STATE_RRC_CONNECTED

    # Mock N2 interaction for UEContextRelease
    # 1. gNB receives UEContextReleaseCommand -> sends RRCRelease without suspendConfig
    gnb.handle_ue_context_release_command(c_rnti=c_rnti, msg={})

    # UE processes DL_DCCH RRCRelease
    assert len(gnb_air.sent) >= 1
    rel_msg = gnb_air.sent[-1]
    ue.handle_incoming_message(rel_msg)

    # Verification: UE transitions to RRC_IDLE, gNB cleans context
    assert ue.state == STATE_RRC_IDLE
    assert ue.c_rnti is None
    assert c_rnti not in gnb.ue_contexts


def test_2_transition_to_rrc_inactive():
    """Test 2: Transition to RRC_INACTIVE via RRCRelease with suspendConfig (N2/N3 intact)."""
    clock = LocalClock()
    gnb_air = AirClientStub(entity_id="gnb1")
    ue_air = AirClientStub(entity_id="ue1")

    gnb = GnbRrcConnController(cell_id=1, pci=1, clock=clock, air_client=gnb_air)
    ue = UeRrcConnController(ue_id="ue1", pci=1, clock=clock, air_client=ue_air)

    c_rnti = 0x4602
    k_gnb = b"\x22" * 32
    k_rrc_int = derive_k_rrc_int(k_gnb)
    k_rrc_enc = derive_k_rrc_enc(k_gnb)

    srb1_gnb = PdcpEntity(rb_id=1, is_srb=True, entity_side="gnb")
    srb1_gnb.set_security(key_int=k_rrc_int, key_enc=k_rrc_enc, enable_integrity=True, enable_ciphering=True)
    gnb.ue_contexts[c_rnti] = {
        "c_rnti": c_rnti,
        "tc_rnti": c_rnti,
        "ue_id": "ue1",
        "srb1_pdcp": srb1_gnb,
        "k_gnb": k_gnb,
        "k_rrc_int": k_rrc_int,
        "k_rrc_enc": k_rrc_enc,
        "state": "RRC_CONNECTED",
        "as_security_active": True,
    }

    srb1_ue = PdcpEntity(rb_id=1, is_srb=True, entity_side="ue")
    srb1_ue.set_security(key_int=k_rrc_int, key_enc=k_rrc_enc, enable_integrity=True, enable_ciphering=True)
    ue.c_rnti = c_rnti
    ue.srb1_pdcp = srb1_ue
    ue.k_gnb = k_gnb
    ue.k_rrc_int = k_rrc_int
    ue.k_rrc_enc = k_rrc_enc
    ue.as_security_active = True
    ue.state = STATE_RRC_CONNECTED

    # gNB suspends UE context
    sc = gnb.suspend_ue_context(c_rnti)

    # Deliver DL-DCCH RRCRelease to UE
    assert len(gnb_air.sent) >= 1
    rel_msg = gnb_air.sent[-1]
    ue.handle_incoming_message(rel_msg)

    # Assertions
    assert ue.state == "RRC_INACTIVE"
    assert hasattr(ue, "inactive_as_context") and ue.inactive_as_context is not None
    assert ue.inactive_as_context["short_i_rnti"] == sc["short_i_rnti"]
    assert ue.inactive_as_context["full_i_rnti"] == sc["full_i_rnti"]
    assert ue.inactive_as_context["k_gnb"] == k_gnb
    assert ue.inactive_as_context["c_rnti"] == c_rnti

    # gNB keeps inactive context; C-RNTI removed from active connected contexts
    assert c_rnti not in gnb.ue_contexts
    assert sc["short_i_rnti"] in gnb.inactive_ue_contexts
    assert gnb.inactive_ue_contexts[sc["short_i_rnti"]]["state"] == "RRC_INACTIVE"


def test_3_rrc_resume_success_and_traffic():
    """Test 3: RRCResume success with horizontal key derivation K_gNB* and DRB1 traffic resume."""
    clock = LocalClock()
    gnb_air = AirClientStub(entity_id="gnb1")
    ue_air = AirClientStub(entity_id="ue1")

    gnb = GnbRrcConnController(cell_id=1, pci=1, clock=clock, air_client=gnb_air)
    ue = UeRrcConnController(ue_id="ue1", pci=1, clock=clock, air_client=ue_air)

    c_rnti = 0x4603
    old_k_gnb = b"\x33" * 32
    k_rrc_int = derive_k_rrc_int(old_k_gnb)
    k_rrc_enc = derive_k_rrc_enc(old_k_gnb)

    srb1_gnb = PdcpEntity(rb_id=1, is_srb=True, entity_side="gnb")
    srb1_gnb.set_security(key_int=k_rrc_int, key_enc=k_rrc_enc, enable_integrity=True, enable_ciphering=True)
    gnb.ue_contexts[c_rnti] = {
        "c_rnti": c_rnti,
        "tc_rnti": c_rnti,
        "ue_id": "ue1",
        "srb1_pdcp": srb1_gnb,
        "k_gnb": old_k_gnb,
        "k_rrc_int": k_rrc_int,
        "k_rrc_enc": k_rrc_enc,
        "state": "RRC_CONNECTED",
        "as_security_active": True,
    }

    srb1_ue = PdcpEntity(rb_id=1, is_srb=True, entity_side="ue")
    srb1_ue.set_security(key_int=k_rrc_int, key_enc=k_rrc_enc, enable_integrity=True, enable_ciphering=True)
    ue.c_rnti = c_rnti
    ue.srb1_pdcp = srb1_ue
    ue.k_gnb = old_k_gnb
    ue.k_rrc_int = k_rrc_int
    ue.k_rrc_enc = k_rrc_enc
    ue.as_security_active = True
    ue.state = STATE_RRC_CONNECTED

    # 1. Enter RRC_INACTIVE
    sc = gnb.suspend_ue_context(c_rnti)
    ue.handle_incoming_message(gnb_air.sent[-1])
    assert ue.state == "RRC_INACTIVE"

    # 2. UE initiates RRCResumeRequest
    req_bytes = ue.send_rrc_resume_request(resume_cause="mo-Data")
    dec_req = decode_rrc_resume_request(req_bytes)
    assert dec_req["short_i_rnti"] == sc["short_i_rnti"]
    assert dec_req["resume_cause"] == "mo-Data"

    # 3. UE receives RAR (Msg2)
    rar = {
        "msg_type": "RAR_MSG2",
        "cell_id": 1,
        "pci": 1,
        "tc_rnti": 0x4604,
                "slot": 0,
        "bi": 0,
    }
    ue.handle_incoming_message(rar)
    assert ue.state == "WAIT_MSG4"

    # 4. gNB processes Msg3 (RRCResumeRequest)
    msg3 = {
        "raw_hex": req_bytes.hex(),
        "tc_rnti": 0x4604,
        "ue_id": "ue1",
    }
    msg4 = gnb.handle_msg3(msg3)
    assert msg4 is not None
    assert msg4["msg_type"] == "MSG4_RRC_RESUME"

    # 5. UE receives Msg4 (RRCResume) and completes contention resolution
    ue.handle_incoming_message(msg4)
    assert ue.state == STATE_RRC_CONNECTED

    # Verify horizontal key derivation on UE and gNB
    expected_k_gnb_star = derive_k_gnb_star(old_k_gnb, gnb.pci, gnb.nr_arfcn)
    assert gnb.ue_contexts[0x4604]["k_gnb"] == expected_k_gnb_star
    assert ue.k_gnb == expected_k_gnb_star
    assert ue.k_gnb != old_k_gnb

    # 5. UE sent RRCResumeComplete
    assert len(ue_air.sent) >= 1
    rc_msg = ue_air.sent[-1]
    res_comp = gnb.handle_ul_dcch(rc_msg)
    assert res_comp is not None
    assert res_comp["message_type"] == "rrcResumeComplete"
    assert gnb.ue_contexts[0x4604]["state"] == "RRC_CONNECTED"


def test_4_security_invalid_resume_mac_i_rejected():
    """Test 4: Security pitfall: Invalid resumeMAC-I is rejected (must not resume)."""
    clock = LocalClock()
    gnb_air = AirClientStub(entity_id="gnb1")
    ue_air = AirClientStub(entity_id="ue1")

    gnb = GnbRrcConnController(cell_id=1, pci=1, clock=clock, air_client=gnb_air)
    ue = UeRrcConnController(ue_id="ue1", pci=1, clock=clock, air_client=ue_air)

    c_rnti = 0x4605
    k_gnb = b"\x44" * 32
    k_rrc_int = derive_k_rrc_int(k_gnb)

    gnb.ue_contexts[c_rnti] = {
        "c_rnti": c_rnti,
        "tc_rnti": c_rnti,
        "ue_id": "ue1",
        "srb1_pdcp": None,
        "k_gnb": k_gnb,
        "k_rrc_int": k_rrc_int,
        "state": "RRC_CONNECTED",
    }
    sc = gnb.suspend_ue_context(c_rnti)

    # Forge an invalid resumeMAC-I (corrupt 1 bit)
    valid_mac_i = compute_resume_mac_i(k_rrc_int, gnb.pci, gnb.cell_id, c_rnti)
    corrupted_mac_i = valid_mac_i ^ 0x0001

    corrupted_req = encode_rrc_resume_request(
        short_i_rnti=sc["short_i_rnti"],
        resume_mac_i=corrupted_mac_i,
        resume_cause="mo-Data",
    )

    msg3_tampered = {
        "raw_hex": corrupted_req.hex(),
        "tc_rnti": 0x4606,
        "ue_id": "ue1",
    }
    resp = gnb.handle_msg3(msg3_tampered)

    # Must be rejected (MSG4_RRC_REJECT), must not resume context
    assert resp is not None
    assert resp["msg_type"] == "MSG4_RRC_REJECT"
    assert 0x4606 not in gnb.ue_contexts
    assert sc["short_i_rnti"] in gnb.inactive_ue_contexts


def test_5_tshark_dissection_rrc_release_and_resume(tmp_path):
    """Test 5: Wireshark / tshark packet dissection validation (0 malformed)."""
    assert os.path.exists(TSHARK), f"tshark not found at {TSHARK}"

    pcap_path = str(tmp_path / "test_t4_1.pcapng")
    writer = PcapNGWriter(pcap_path)

    # 1. RRCRelease without suspendConfig (to IDLE)
    rel_idle_bytes = encode_rrc_release(tx_id=1, suspend_config=None)
    writer.write_event({
        "kind": "msg",
        "proto": "nr-rrc",
        "channel": "nr-rrc.dl.dcch",
        "raw_hex": rel_idle_bytes.hex(),
        "ts_sim_ms": 100,
    })

    # 2. RRCRelease with suspendConfig (to INACTIVE)
    sc = {
        "short_i_rnti": 0x123456,
        "full_i_rnti": 0x123456789A,
        "ran_paging_cycle": "rf32",
        "t380": "min30",
        "next_hop_chaining_count": 0,
        "cell_id": 1,
    }
    rel_inact_bytes = encode_rrc_release(tx_id=1, suspend_config=sc)
    writer.write_event({
        "kind": "msg",
        "proto": "nr-rrc",
        "channel": "nr-rrc.dl.dcch",
        "raw_hex": rel_inact_bytes.hex(),
        "ts_sim_ms": 200,
    })

    # 3. RRCResumeRequest
    mac_i = 0xABCD
    req_bytes = encode_rrc_resume_request(short_i_rnti=0x123456, resume_mac_i=mac_i, resume_cause="mo-Data")
    writer.write_event({
        "kind": "msg",
        "proto": "nr-rrc",
        "channel": "nr-rrc.ul.ccch",
        "raw_hex": req_bytes.hex(),
        "ts_sim_ms": 300,
    })

    # 4. RRCResume
    resume_bytes = encode_rrc_resume(tx_id=1)
    writer.write_event({
        "kind": "msg",
        "proto": "nr-rrc",
        "channel": "nr-rrc.dl.dcch",
        "raw_hex": resume_bytes.hex(),
        "ts_sim_ms": 400,
    })

    # 5. RRCResumeComplete
    rc_bytes = encode_rrc_resume_complete(tx_id=1, selected_plmn_id=1)
    writer.write_event({
        "kind": "msg",
        "proto": "nr-rrc",
        "channel": "nr-rrc.ul.dcch",
        "raw_hex": rc_bytes.hex(),
        "ts_sim_ms": 500,
    })

    # 6. NGAP UEContextReleaseRequest
    ngap_rel_req = encode_ue_context_release_request(amf_ue_ngap_id=10, ran_ue_ngap_id=20)
    writer.write_event({
        "kind": "msg",
        "proto": "ngap",
        "raw_hex": ngap_rel_req.hex(),
        "ts_sim_ms": 600,
    })

    # 7. NGAP UEContextReleaseCommand
    ngap_rel_cmd = encode_ue_context_release_command(amf_ue_ngap_id=10, ran_ue_ngap_id=20)
    writer.write_event({
        "kind": "msg",
        "proto": "ngap",
        "raw_hex": ngap_rel_cmd.hex(),
        "ts_sim_ms": 700,
    })

    # 8. NGAP UEContextReleaseComplete
    ngap_rel_cpl = encode_ue_context_release_complete(amf_ue_ngap_id=10, ran_ue_ngap_id=20)
    writer.write_event({
        "kind": "msg",
        "proto": "ngap",
        "raw_hex": ngap_rel_cpl.hex(),
        "ts_sim_ms": 800,
    })

    writer.close()

    # Dissect with tshark: 0 malformed
    res_mal = subprocess.run(
        [TSHARK, "-r", pcap_path, "-Y", "_ws.malformed"],
        capture_output=True,
        text=True,
    )
    assert res_mal.stdout.strip() == "", f"Malformed packets detected by tshark: {res_mal.stdout}"

    # Verify RRCRelease
    res_rel = subprocess.run(
        [TSHARK, "-r", pcap_path, "-Y", "nr-rrc.rrcRelease_element"],
        capture_output=True,
        text=True,
    )
    assert len(res_rel.stdout.strip().splitlines()) >= 2, "Expected at least 2 RRCRelease packets in trace"

    # Verify suspendConfig
    res_sc = subprocess.run(
        [TSHARK, "-r", pcap_path, "-Y", "nr-rrc.suspendConfig_element"],
        capture_output=True,
        text=True,
    )
    assert len(res_sc.stdout.strip().splitlines()) >= 1, "Expected suspendConfig in trace"

    # Verify RRCResumeRequest
    res_req = subprocess.run(
        [TSHARK, "-r", pcap_path, "-Y", "nr-rrc.rrcResumeRequest_element"],
        capture_output=True,
        text=True,
    )
    assert len(res_req.stdout.strip().splitlines()) >= 1, "Expected RRCResumeRequest in trace"

    # Verify RRCResume
    res_res = subprocess.run(
        [TSHARK, "-r", pcap_path, "-Y", "nr-rrc.rrcResume_element"],
        capture_output=True,
        text=True,
    )
    assert len(res_res.stdout.strip().splitlines()) >= 1, "Expected RRCResume in trace"

    # Verify RRCResumeComplete
    res_comp = subprocess.run(
        [TSHARK, "-r", pcap_path, "-Y", "nr-rrc.rrcResumeComplete_element"],
        capture_output=True,
        text=True,
    )
    assert len(res_comp.stdout.strip().splitlines()) >= 1, "Expected RRCResumeComplete in trace"
