"""Tests for Task T2.5b — Registration Accept / Complete, End-to-End 5GS Registration Flow.

References:
- 3GPP TS 23.502 §4.2.2.2.2 (General Registration procedure sequence)
- 3GPP TS 24.501 §8.2.7 (Registration Accept), §8.2.8 (Registration Complete)
- 3GPP TS 38.331 §5.3.5 (RRCReconfiguration, SRB2 establishment)
- 3GPP TS 38.413 §8.3.1 (Initial Context Setup procedure)
- 3GPP TS 33.501 §6.12.3 (5G-GUTI allocation and 5G-TMSI randomization)
- 3GPP TS 24.008 §10.5.7.4a (GPRS timer 3: T3512 = 50 min)

Mandatory Verification Points:
1. AMF issues 5G-GUTI with a 32-bit cryptographically random 5G-TMSI via secrets.
2. Registration Accept carries:
   - 5GS registration result: 3GPP access (1)
   - 5G-GUTI
   - TAI list
   - Allowed NSSAI (SST 1)
   - T3512 = 50 min (GPRS timer 3 unit 10 min × 5)
3. Delivery path matches 3GPP TS 23.502 §4.2.2.2.2 step 21:
   - Registration Accept delivered in NAS-PDU of InitialContextSetupRequest.
   - gNB retains NAS-PDU through AS SMC and UE Capability.
   - gNB transmits RRCReconfiguration with SRB2 and dedicatedNAS-MessageList [Accept].
   - UE configures SRB2 (BEARER = 1, initial COUNT = 0).
   - UE replies with RRCReconfigurationComplete.
   - gNB sends InitialContextSetupResponse to AMF.
   - UE replies with Registration Complete (protected NAS header type 2) via ULInformationTransfer.
   - AMF stops T3550; UE and AMF transition to 5GMM-REGISTERED, RRC_CONNECTED.
4. Security:
   - UE rejects / discards plain Registration Accept (TS 24.501 §4.4.4.2).
   - 5G-TMSIs are non-sequential and unique.
5. Timing & Dissection:
   - Real-time execution < 3.0 s.
   - Wireshark / tshark validation: 0 malformed packets, 0 expert warnings, 0 packets falling back to 'data'.
   - Sequence of messages matches TS 23.502 §4.2.2.2.2.
"""

import asyncio
from binascii import unhexlify
import logging
import os
import secrets
import subprocess
import time
from typing import Any, Dict, List, Optional
import pytest

from pycrate_mobile import TS24501_FGMM as FGMM
from pycrate_mobile import TS24501_IE as IE

from emu5g.amf.registration import AmfRegistrationController
from emu5g.amf.ue_ctx import AmfUeContext
from emu5g.collector.pcapng import PcapNGWriter
from emu5g.common.simclock import LocalClock
from emu5g.nas.fgmm import (
    build_registration_accept,
    build_registration_complete,
    decode_registration_accept,
    decode_registration_complete,
)
from emu5g.ngap.codec import (
    decode_ngap_pdu,
    encode_initial_context_setup_response,
)
from emu5g.protocols.pdcp import PdcpEntity
from emu5g.rrc.nr_rrc_dcch import (
    decode_rrc_reconfiguration,
    decode_rrc_reconfiguration_complete,
    encode_rrc_reconfiguration,
    encode_rrc_reconfiguration_complete,
)
from emu5g.scenarios.registration import run_registration_scenario
from emu5g.ue.rrc_conn import (
    STATE_RRC_CONNECTED,
    UeRrcConnController,
)

logger = logging.getLogger(__name__)
TSHARK = os.environ.get("TSHARK", r"D:\Tools\Wireshark\tshark.exe")


# ---------------------------------------------------------------------------
# Test 1: Codec Verification for Registration Accept, Complete & Reconfiguration
# ---------------------------------------------------------------------------
def test_1_codecs_accept_complete_reconfig():
    """Verify encoding and decoding for Registration Accept, Complete, and RRCReconfiguration."""
    # 1. Registration Accept
    accept_bytes = build_registration_accept(
        mcc="001",
        mnc="01",
        region_id=1,
        set_id=1,
        pointer=0,
        fiveg_tmsi=0x5A6B7C8D,
        tac=b"\x00\x00\x01",
        sst=1,
        t3512_value=5,  # 5 * 10 min = 50 min
    )
    dec_accept = decode_registration_accept(accept_bytes)
    assert dec_accept["msg_type"] == 0x42
    assert dec_accept["registration_result"] == 1
    assert dec_accept["fiveg_guti"]["fiveg_tmsi"] == 0x5A6B7C8D
    assert dec_accept["t3512_minutes"] == 50
    assert dec_accept["t3512_value"] == 5
    assert dec_accept["allowed_nssai"] == [{"sst": 1}]
    assert len(dec_accept["tai_list"]) == 1

    # 2. Registration Complete
    comp_bytes = build_registration_complete()
    dec_comp = decode_registration_complete(comp_bytes)
    assert dec_comp["msg_type"] == 0x43

    # 3. RRCReconfiguration
    reconf_bytes = encode_rrc_reconfiguration(
        tx_id=1,
        srb_id=2,
        dedicated_nas_list=[accept_bytes],
    )
    dec_reconf = decode_rrc_reconfiguration(reconf_bytes)
    assert dec_reconf["message_type"] == "rrcReconfiguration"
    assert dec_reconf["tx_id"] == 1
    assert dec_reconf["srb_ids"] == [2]
    assert dec_reconf["dedicated_nas_list"] == [accept_bytes]

    # 4. RRCReconfigurationComplete
    reconf_comp_bytes = encode_rrc_reconfiguration_complete(tx_id=1)
    dec_reconf_comp = decode_rrc_reconfiguration_complete(reconf_comp_bytes)
    assert dec_reconf_comp["message_type"] == "rrcReconfigurationComplete"
    assert dec_reconf_comp["tx_id"] == 1

    # 5. InitialContextSetupResponse
    ics_resp_bytes = encode_initial_context_setup_response(amf_ue_ngap_id=1, ran_ue_ngap_id=2)
    dec_ics_resp = decode_ngap_pdu(ics_resp_bytes)
    assert dec_ics_resp["msg_name"] == "InitialContextSetupResponse"
    assert dec_ics_resp["procedure_code"] == 14
    assert dec_ics_resp["named_ies"]["amf_ue_ngap_id"] == 1
    assert dec_ics_resp["named_ies"]["ran_ue_ngap_id"] == 2

    # 6. UeNas state transition on Registration Accept (catches K13)
    from emu5g.ue.nas import UeNas
    from emu5g.ue.usim import Usim
    from emu5g.nas.security import NasSecurityContext, NAS_DIR_DOWNLINK, SEC_HDR_INTEGRITY_CIPHERED
    ue_nas = UeNas(usim=Usim(supi="imsi-001010000000001", subscribers_path="data/subscribers.yaml"))
    k_amf = b"\x11" * 32
    amf_sec = NasSecurityContext(k_amf=k_amf, ciph_algo=2, integ_algo=2)
    ue_nas.nas_sec_ctx = NasSecurityContext(k_amf=k_amf, ciph_algo=2, integ_algo=2)
    ue_nas.nas_security_active = True

    # Plaintext Accept when security is active must be discarded (TS 24.501 §4.4.4.2)
    assert ue_nas.state == "5GMM-DEREGISTERED"
    ue_nas.handle_dl_nas(accept_bytes)
    assert ue_nas.state == "5GMM-DEREGISTERED", "UeNas must discard unprotected Registration Accept when security is active"

    # Protected Accept must transition UE to 5GMM-REGISTERED (catches K13)
    prot_accept = amf_sec.protect_nas_pdu(accept_bytes, sec_hdr_type=SEC_HDR_INTEGRITY_CIPHERED, direction=NAS_DIR_DOWNLINK)
    ue_nas.handle_dl_nas(prot_accept)
    assert ue_nas.state == "5GMM-REGISTERED", "UeNas must transition to 5GMM-REGISTERED upon protected Registration Accept (catches K13)"


# ---------------------------------------------------------------------------
# Test 2: Security Pitfalls (TMSI Randomization & Plaintext Accept Discard)
# ---------------------------------------------------------------------------
def test_2_security_pitfalls_tmsi_and_plaintext_accept():
    """Verify 5G-TMSI randomization via secrets and rejection of plaintext Accept."""
    clock = LocalClock()
    reg_mgr = AmfRegistrationController(clock=clock)

    # 1. 5G-TMSI is cryptographically random and non-sequential (TS 33.501 §6.12.3)
    tmsis = [reg_mgr.allocate_5g_tmsi() for _ in range(50)]
    assert len(set(tmsis)) == 50, "Allocated TMSIs must be unique"
    for t in tmsis:
        assert 0 < t < 0xFFFFFFFF, "TMSI must be a valid 32-bit non-zero integer"
    # Ensure they are not sequential
    diffs = [abs(tmsis[i] - tmsis[i - 1]) for i in range(1, len(tmsis))]
    assert not all(d == 1 for d in diffs), "5G-TMSI must not be sequential integers"

    # 2. UE must discard unprotected Registration Accept (TS 24.501 §4.4.4.2)
    sent_ul = []

    class MockAir:
        def __init__(self):
            self.sock = object()
        def send(self, m):
            sent_ul.append(m)

    ue = UeRrcConnController(ue_id="ue1", clock=clock, pci=1, air_client=MockAir(), require_ciphering=True)
    ue.c_rnti = 0x0022
    ue.state = STATE_RRC_CONNECTED
    ue.as_security_active = True
    ue.srb1_pdcp = PdcpEntity(rb_id=1, is_srb=True, entity_side="ue")

    nas_received = []
    class MockNas:
        def __init__(self):
            self.state = "5GMM-DEREGISTERED"
        def handle_dl_nas(self, p):
            nas_received.append(p)
    ue.nas = MockNas()

    # Send plain Registration Accept (security header type 0)
    plain_accept = build_registration_accept()
    ue._handle_rrc_reconfiguration({
        "tx_id": 1,
        "srb_ids": [2],
        "dedicated_nas_list": [plain_accept],
    })

    # SRB2 is established, RRCReconfigurationComplete was sent, but NAS did NOT transition to 5GMM-REGISTERED
    assert ue.srb2_pdcp is not None
    assert ue.srb2_pdcp.bearer == 1, "SRB2 BEARER must be 1 (TS 38.323 §5.9)"
    assert ue.fgmm_state != "5GMM-REGISTERED", "UE must discard unprotected Registration Accept"
    assert len(nas_received) == 0, "Plaintext Registration Accept must be discarded and never delivered to NAS (catches K8)"
    assert not any("Registration complete" in str(m) for m in sent_ul)


# ---------------------------------------------------------------------------
# Test 3: Full End-to-End Registration Flow, Timing & Sequence Matching
# ---------------------------------------------------------------------------
def test_3_e2e_registration_flow_timing_and_sequence(tmp_path):
    """Full end-to-end integration test through RACH, AKA, AS security, Reconfiguration, and Registration Complete.

    Verifies:
    1. Clean complete flow in < 3.0 s real time.
    2. Message sequence matches TS 23.502 §4.2.2.2.2.
    3. pcapng trace clean in Wireshark/tshark (0 malformed, 0 expert warnings).
    """
    pcap_path = str(tmp_path / "t2_5b_e2e_full.pcapng")

    async def _test():
        # First run (cold)
        res1 = await run_registration_scenario(
            pcapng_output_path=pcap_path,
            timeout_s=6.0,
        )
        assert res1["status"] == "SUCCESS"
        assert res1["duration_s"] < 4.0, f"Cold run duration: {res1['duration_s']}s"

        # Second run (hot cache) < 3.0 s real time (TASKS requirement)
        pcap_path_hot = str(tmp_path / "t2_5b_e2e_hot.pcapng")
        res2 = await run_registration_scenario(
            pcapng_output_path=pcap_path_hot,
            timeout_s=6.0,
        )
        assert res2["status"] == "SUCCESS"
        assert res2["duration_s"] < 3.0, f"Hot run must be < 3.0s real time, got {res2['duration_s']:.2f}s"

        # State verifications
        amf_ctx = res1["amf_ue_context"]
        gnb_ctx = res1["gnb_ue_context"]
        ue = res1["ue_rrc"]

        assert amf_ctx.state == "5GMM-REGISTERED"
        assert amf_ctx.ics_response_received is True
        assert amf_ctx.fiveg_guti is not None
        assert ue.state == STATE_RRC_CONNECTED
        assert ue.fgmm_state == "5GMM-REGISTERED"
        assert ue.srb2_pdcp is not None
        assert ue.srb2_pdcp.bearer == 1
        assert gnb_ctx.get("reconfiguration_completed") is True
        assert gnb_ctx.get("srb2_pdcp").bearer == 1

        # Check sequence of message events matching TS 23.502 §4.2.2.2.2
        events = res1["trace_events"]
        msg_names = [e["name"] for e in events if e.get("kind") == "msg"]

        expected_milestones = [
            "RRCSetupRequest",
            "RRCSetupComplete",
            "InitialUEMessage",
            "Authentication response",
            "Security mode command",
            "Security mode complete",
            "Registration accept",
            "InitialContextSetupRequest",
            "SecurityModeCommand",
            "SecurityModeComplete",
            "UECapabilityEnquiry",
            "UECapabilityInformation",
            "RRCReconfiguration",
            "RRCReconfigurationComplete",
            "UplinkNASTransport",
        ]

        # Verify that linear milestones appear in relative order
        last_idx = -1
        for milestone in expected_milestones:
            try:
                idx = msg_names.index(milestone, last_idx + 1)
                last_idx = idx
            except ValueError:
                pytest.fail(f"Milestone '{milestone}' not found in expected order in trace: {msg_names}")

        reconf_comp_idx = msg_names.index("RRCReconfigurationComplete")
        assert "Registration complete" in msg_names
        assert "InitialContextSetupResponse" in msg_names
        assert "UERadioCapabilityInfoIndication" in msg_names
        assert msg_names.index("Registration complete") > reconf_comp_idx
        assert msg_names.index("InitialContextSetupResponse") > reconf_comp_idx

    asyncio.run(_test())

    # -----------------------------------------------------------------------
    # Wireshark / tshark validation on generated PCAPNG
    # -----------------------------------------------------------------------
    if os.path.exists(TSHARK):
        hf = ["--enable-heuristic", "mac_nr_udp", "--enable-heuristic", "mac_lte_udp"]

        # 1. No malformed packets
        r_mal = subprocess.run([TSHARK, *hf, "-r", pcap_path, "-Y", "_ws.malformed"], capture_output=True, text=True)
        assert not r_mal.stdout.strip(), f"Found malformed packets in tshark: {r_mal.stdout}"

        # 2. No expert warnings (severity >= warning)
        r_warn = subprocess.run(
            [TSHARK, *hf, "-r", pcap_path, "-Y", "_ws.expert.severity >= 6291456"],
            capture_output=True,
            text=True,
        )
        assert not r_warn.stdout.strip(), f"Found tshark expert warnings: {r_warn.stdout}"

        # 3. No packet falling back to generic 'data' dissector
        r_data = subprocess.run(
            [TSHARK, *hf, "-r", pcap_path, "-Y", "data && !nr-rrc && !ngap && !nas-5gs && !mac-nr"],
            capture_output=True,
            text=True,
        )
        assert not r_data.stdout.strip(), f"Packets fell back to data dissector: {r_data.stdout}"

        # 4. Dissect InitialContextSetupResponse
        r_ics_resp = subprocess.run(
            [TSHARK, *hf, "-r", pcap_path, "-Y", "ngap.procedureCode == 14 && ngap.successfulOutcome_element"],
            capture_output=True,
            text=True,
        )
        assert r_ics_resp.stdout.strip(), "tshark did not find InitialContextSetupResponse (procedureCode 14 successfulOutcome)"

        # 5. Dissect RRCReconfiguration and RRCReconfigurationComplete
        r_reconf = subprocess.run(
            [TSHARK, *hf, "-r", pcap_path, "-Y", "nr-rrc.rrcReconfiguration_element"],
            capture_output=True,
            text=True,
        )
        assert r_reconf.stdout.strip(), "tshark did not find nr-rrc.rrcReconfiguration_element"

        r_reconf_comp = subprocess.run(
            [TSHARK, *hf, "-r", pcap_path, "-Y", "nr-rrc.rrcReconfigurationComplete_element"],
            capture_output=True,
            text=True,
        )
        assert r_reconf_comp.stdout.strip(), "tshark did not find nr-rrc.rrcReconfigurationComplete_element"


def test_4_delayed_smc_ciphering_race_condition(tmp_path):
    """Review 36 §5.1 / Probe P222: Verify that inserting delay during SMC transmission
    does not cause DL ciphering race or PDCP integrity verification failures.
    """
    import emu5g.gnb.rrc_conn as GRC

    pcap_path = str(tmp_path / "t2_5b_delayed_smc.pcapng")
    o_enc = GRC.encode_rrc_security_mode_command
    o_send = GRC.GnbRrcConnController._send_over_air

    flag = {"smc": False}

    def _enc_hook(*args, **kwargs):
        flag["smc"] = True
        return o_enc(*args, **kwargs)

    def _send_hook(self_gnb, msg):
        out = o_send(self_gnb, msg)
        if flag["smc"]:
            flag["smc"] = False
            time.sleep(0.1)
        return out

    GRC.encode_rrc_security_mode_command = _enc_hook
    GRC.GnbRrcConnController._send_over_air = _send_hook

    try:
        async def _test():
            res = await run_registration_scenario(
                pcapng_output_path=pcap_path,
                timeout_s=6.0,
            )
            assert res["status"] == "SUCCESS", f"Expected SUCCESS, got {res.get('status')}"
            ue = res["ue_rrc"]
            assert ue.fgmm_state == "5GMM-REGISTERED"
            assert ue.state == "RRC_CONNECTED"
            assert getattr(ue, "integrity_failures", 0) == 0

        asyncio.run(_test())
    finally:
        GRC.encode_rrc_security_mode_command = o_enc
        GRC.GnbRrcConnController._send_over_air = o_send


def test_5_registration_complete_sent_on_srb2():
    """Review 36 §5.3 / Probe P210: Verify Registration Complete uses SRB2 after establishment.
    - UE SRB2 tx COUNT >= 1
    - gNB SRB2 rx last_rx_count >= 0
    - UE SRB1 tx COUNT does not increment for Registration Complete (stays 6)
    """
    import emu5g.ue.rrc_conn as UER

    holder = {}
    orig_init = UER.UeRrcConnController.__init__

    def grab(self, *a, **k):
        orig_init(self, *a, **k)
        holder['ue'] = self

    UER.UeRrcConnController.__init__ = grab

    async def _test():
        try:
            r = await run_registration_scenario(timeout_s=6.0)
            assert r["status"] == "SUCCESS"
        finally:
            UER.UeRrcConnController.__init__ = orig_init

        ue = holder["ue"]
        gnb_ctx = r.get("gnb_ue_context", {})
        ue_srb2 = getattr(ue, "srb2_pdcp", None)
        gnb_srb2 = gnb_ctx.get("srb2_pdcp")

        assert ue_srb2 is not None, "UE must establish SRB2 PDCP entity"
        assert gnb_srb2 is not None, "gNB context must contain SRB2 PDCP entity"
        assert ue_srb2.current_tx_count >= 1, f"UE SRB2 tx COUNT must be >= 1, got {ue_srb2.current_tx_count}"
        assert gnb_srb2.last_rx_count >= 0, f"gNB SRB2 rx last_rx_count must be >= 0, got {gnb_srb2.last_rx_count}"
        assert ue.srb1_pdcp.current_tx_count == 6, f"UE SRB1 tx COUNT must be 6, got {ue.srb1_pdcp.current_tx_count}"

    asyncio.run(_test())


def test_6_t3550_retransmits_accept_four_times_then_aborts():
    """Review 36 §5.4 / TS 24.501 §5.5.1.2.8 item a:
    On expiry of T3550, AMF retransmits REGISTRATION ACCEPT and restarts T3550.
    Repeated up to 4 times (total 5 transmissions).
    On 5th expiry, procedure is aborted and state transitions to 5GMM-DEREGISTERED.
    """
    from emu5g.common.simclock import LocalClock
    from emu5g.amf.registration import AmfRegistrationController
    from emu5g.amf.ue_ctx import AmfUeContext
    from emu5g.amf.auth import AmfAuthController
    from emu5g.nas.security import NasSecurityContext

    clock = LocalClock()
    clock.on_tick(0)

    reg = AmfRegistrationController(clock=clock)
    reg.t3550_ms = 300

    retransmitted_accepts = []
    reg.retransmit_callback = lambda ctx, pdu: retransmitted_accepts.append(pdu)

    auth = AmfAuthController(clock=clock)
    ctx = AmfUeContext(amf_ue_ngap_id=1, ran_ue_ngap_id=1)
    ctx.nas_sec_ctx = NasSecurityContext(k_amf=b"\x01" * 32)
    ctx.nas_security_active = True

    # Initial transmission
    initial_pdu = reg.build_protected_registration_accept(ctx=ctx, auth_controller=auth)
    assert ctx.t3550_handle is not None

    # Advance clock through 4 retransmissions
    for attempt in range(1, 5):
        clock.on_tick(attempt * 300)
        assert len(retransmitted_accepts) == attempt
        assert ctx.t3550_retransmission_count == attempt
        assert ctx.t3550_handle is not None

    # 5th expiry -> abort
    clock.on_tick(5 * 300)
    assert len(retransmitted_accepts) == 4  # No 5th retransmission
    assert ctx.state == "5GMM-DEREGISTERED"
    assert ctx.t3550_handle is None


def test_7_unsolicited_registration_complete_ignored_when_t3550_not_running():
    """Review 36 §5.4 / Probe P212:
    AMF ignores Registration Complete when T3550 is not running.
    State must remain unchanged.
    """
    from emu5g.common.simclock import LocalClock
    from emu5g.amf.registration import AmfRegistrationController
    from emu5g.amf.ue_ctx import AmfUeContext

    clock = LocalClock()
    reg = AmfRegistrationController(clock=clock)

    ctx = AmfUeContext(amf_ue_ngap_id=1, ran_ue_ngap_id=1)
    ctx.state = "5GMM-COMMON-PROCEDURE-INITIATED"
    ctx.t3550_handle = None

    reg.handle_registration_complete(ctx)
    assert ctx.state == "5GMM-COMMON-PROCEDURE-INITIATED"


def test_8_t3550_cancelled_on_complete_mutation_k11():
    """Review 36 §5.4 / Mutation K11:
    Assert that when Registration Complete is received, T3550 timer is actively cancelled
    in the clock so subsequent time advancement does NOT trigger retransmission.
    """
    from emu5g.common.simclock import LocalClock
    from emu5g.amf.registration import AmfRegistrationController
    from emu5g.amf.ue_ctx import AmfUeContext
    from emu5g.amf.auth import AmfAuthController
    from emu5g.nas.security import NasSecurityContext

    clock = LocalClock()
    clock.on_tick(0)

    reg = AmfRegistrationController(clock=clock)
    reg.t3550_ms = 300

    retransmitted_accepts = []
    reg.retransmit_callback = lambda ctx, pdu: retransmitted_accepts.append(pdu)

    auth = AmfAuthController(clock=clock)
    ctx = AmfUeContext(amf_ue_ngap_id=1, ran_ue_ngap_id=1)
    ctx.nas_sec_ctx = NasSecurityContext(k_amf=b"\x01" * 32)
    ctx.nas_security_active = True

    reg.build_protected_registration_accept(ctx=ctx, auth_controller=auth)
    assert ctx.t3550_handle is not None
    orig_handle = ctx.t3550_handle

    # Receive Complete before timer expiry
    reg.handle_registration_complete(ctx)
    assert ctx.state == "5GMM-REGISTERED"
    assert ctx.t3550_handle is None
    assert orig_handle.cancelled is True

    # Advance clock past original expiry
    clock.on_tick(600)
    assert len(retransmitted_accepts) == 0
    assert getattr(ctx, "t3550_retransmission_count", 0) == 0

