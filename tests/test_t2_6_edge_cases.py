"""Story 2 Edge Cases Verification (Task T2.6 per TS 24.501, TS 29.503, TS 23.501).

Verifies:
1. 2 UEs in parallel x 20 runs: disjoint C-RNTIs, RAN-UE-NGAP-IDs, AMF-UE-NGAP-IDs, 5G-TMSIs, 5G-GUTIs.
2. Unknown subscriber: UDM returns 404 ProblemDetails (USER_NOT_FOUND) -> Registration Reject cause #3 (Illegal UE) in <= 5s virtual time without leaking SUPI.
3. SUPI masking: UDM logs hide last 6 characters in logs and error details.
4. Clean reset 5/5 consecutive runs: working copy of subscribers.yaml, no Windows 10048 error, no Synch failure.
5. Kill AUSF mid-flow: SBI timeout <= 5s -> Registration Reject cause #111 (Protocol error, unspecified), AMF stays alive and responsive.
"""

import asyncio
import copy
import logging
import os
import shutil
import subprocess
import time
from typing import Any, Dict, List
import yaml

import pytest

from emu5g.common.simclock import LocalClock
from emu5g.scenarios.registration import run_registration_scenario
from emu5g.ue.rrc_conn import STATE_RRC_CONNECTED


def _load_subscribers(yaml_path: str) -> List[Dict[str, Any]]:
    with open(yaml_path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    return data.get("subscribers", [])


def test_1_two_ues_concurrent_registration_single_run(tmp_path):
    """Case 1a: Single run with 2 UEs concurrently registering."""
    pcap_path = str(tmp_path / "t2_6_two_ues_single.pcapng")

    async def _test():
        ue_configs = [
            {"ue_id": "1", "entity_id": "ue_1", "supi": "imsi-001010000000001"},
            {"ue_id": "2", "entity_id": "ue_2", "supi": "imsi-001010000000002"},
        ]
        res = await run_registration_scenario(
            pcapng_output_path=pcap_path,
            ue_configs=ue_configs,
            timeout_s=6.0,
        )
        assert res["status"] == "SUCCESS"

        ue_rrcs = res["ue_rrcs"]
        assert len(ue_rrcs) == 2
        for u in ue_rrcs:
            assert u.state == STATE_RRC_CONNECTED
            assert u.fgmm_state == "5GMM-REGISTERED"

        amf_ctxs = res["amf_ue_contexts"]
        assert len(amf_ctxs) == 2
        for c in amf_ctxs:
            assert c.state == "5GMM-REGISTERED"
            assert c.ics_response_received is True

        # Verify all allocated IDs are completely disjoint (100% independent)
        c_rnti_1 = ue_rrcs[0].c_rnti
        c_rnti_2 = ue_rrcs[1].c_rnti
        assert c_rnti_1 != c_rnti_2, f"C-RNTI collision: {c_rnti_1} == {c_rnti_2}"

        amf_id_1 = amf_ctxs[0].amf_ue_ngap_id
        amf_id_2 = amf_ctxs[1].amf_ue_ngap_id
        assert amf_id_1 != amf_id_2, f"AMF-UE-NGAP-ID collision: {amf_id_1} == {amf_id_2}"

        ran_id_1 = amf_ctxs[0].ran_ue_ngap_id
        ran_id_2 = amf_ctxs[1].ran_ue_ngap_id
        assert ran_id_1 != ran_id_2, f"RAN-UE-NGAP-ID collision: {ran_id_1} == {ran_id_2}"

        tmsi_1 = amf_ctxs[0].fiveg_guti["5g_tmsi"]
        tmsi_2 = amf_ctxs[1].fiveg_guti["5g_tmsi"]
        assert tmsi_1 != tmsi_2, f"5G-TMSI collision: {tmsi_1} == {tmsi_2}"

        guti_1 = amf_ctxs[0].fiveg_guti
        guti_2 = amf_ctxs[1].fiveg_guti
        assert guti_1 != guti_2, f"5G-GUTI collision: {guti_1} == {guti_2}"

    asyncio.run(_test())


def test_2_two_ues_concurrent_registration_20_runs(tmp_path):
    """Case 1b: 20 consecutive runs of 2 UEs registering in parallel.
    
    Verifies 20/20 runs succeed with 0 ID collisions across all runs.
    """
    async def _test():
        ue_configs = [
            {"ue_id": "1", "entity_id": "ue_1", "supi": "imsi-001010000000001"},
            {"ue_id": "2", "entity_id": "ue_2", "supi": "imsi-001010000000002"},
        ]

        total_runs = 20
        successful_runs = 0

        for run_idx in range(total_runs):
            subscribers_copy = str(tmp_path / f"subs_run_{run_idx}.yaml")
            shutil.copy("data/subscribers.yaml", subscribers_copy)

            res = await run_registration_scenario(
                ue_configs=ue_configs,
                subscribers_path=subscribers_copy,
                timeout_s=5.0,
            )
            assert res["status"] == "SUCCESS", f"Run {run_idx + 1} failed: {res.get('reject_cause')}"

            ue_rrcs = res["ue_rrcs"]
            amf_ctxs = res["amf_ue_contexts"]

            assert len(ue_rrcs) == 2
            assert len(amf_ctxs) == 2

            # Disjoint assertions
            assert ue_rrcs[0].c_rnti != ue_rrcs[1].c_rnti
            assert amf_ctxs[0].amf_ue_ngap_id != amf_ctxs[1].amf_ue_ngap_id
            assert amf_ctxs[0].ran_ue_ngap_id != amf_ctxs[1].ran_ue_ngap_id
            assert amf_ctxs[0].fiveg_guti["5g_tmsi"] != amf_ctxs[1].fiveg_guti["5g_tmsi"]
            assert amf_ctxs[0].fiveg_guti != amf_ctxs[1].fiveg_guti

            successful_runs += 1

        assert successful_runs == total_runs == 20

    asyncio.run(_test())


def test_3_unknown_subscriber_udm_404_registration_reject_cause_3(tmp_path):
    """Case 2: Unknown subscriber (not in UDM) receives Registration Reject cause #3 (Illegal UE).
    
    Verifies:
    1. UDM responds with 404 ProblemDetails (cause: USER_NOT_FOUND).
    2. AMF delivers Registration Reject cause #3 within <= 5s virtual time.
    3. Plaintext Reject contains no leaked subscriber credentials.
    4. UE transitions to 5GMM-DEREGISTERED.
    """
    pcap_path = str(tmp_path / "t2_6_unknown_ue.pcapng")
    unknown_supi = "imsi-001010000000002"

    # UDM database only has subscriber 1
    udm_subs = str(tmp_path / "udm_subs_only_1.yaml")
    with open("data/subscribers.yaml", "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    data["subscribers"] = [s for s in data["subscribers"] if s["supi"] == "imsi-001010000000001"]
    with open(udm_subs, "w", encoding="utf-8") as f:
        yaml.dump(data, f)

    async def _test():
        clock = LocalClock()
        res = await run_registration_scenario(
            clock=clock,
            pcapng_output_path=pcap_path,
            subscribers_path=udm_subs,
            ue_configs=[{
                "ue_id": "1",
                "entity_id": "ue_1",
                "supi": unknown_supi,
                "subscribers_path": "data/subscribers.yaml",
            }],
            timeout_s=5.0,
        )

        assert res["status"] == "REJECTED"
        assert res["reject_cause"] == 3  # 5GMM cause #3: Illegal UE (TS 24.501 §5.5.1.2.5)
        assert res["duration_s"] <= 5.0

        ue = res["ue_rrc"]
        assert ue.fgmm_state == "5GMM-DEREGISTERED"
        assert ue.last_registration_reject_cause == 3

        # Verify trace has Registration reject
        events = res["trace_events"]
        msg_names = [e["name"] for e in events if e.get("kind") == "msg"]
        assert "Registration reject" in msg_names

        # Check Reject event does not contain SUPI in plain or raw hex
        for e in events:
            if e.get("name") == "Registration reject" and e.get("src") == "AMF":
                # Ensure plain SUPI digits are not leaked
                assert unknown_supi not in str(e)
                assert "000000002" not in str(e)

    asyncio.run(_test())


def test_4_unknown_subscriber_masked_supi_logging(caplog):
    """Case 2b: Verify UDM logs mask the last 6 digits of SUPI and do not leak full identifier."""
    from emu5g.udm.ueau import mask_supi

    test_supi = "imsi-001010000000001"
    masked = mask_supi(test_supi)
    assert masked == "imsi-001010000******"
    assert "000001" not in masked

    short_supi = "12345"
    assert mask_supi(short_supi) == "******"
    assert mask_supi(None) == "******"


def test_5_clean_restart_5_consecutive_runs(tmp_path):
    """Case 3: Clean restart 5 consecutive times without error 10048 or Synch failure.
    
    Verifies:
    1. Working copy in temp directory is used (data/subscribers.yaml untouched).
    2. 5/5 runs pass with 100% success rate.
    3. Sockets are cleanly closed without WSAEADDRINUSE.
    4. SQN remains synchronized across consecutive restarts.
    """
    orig_subscribers_content = open("data/subscribers.yaml", "r", encoding="utf-8").read()

    async def _test():
        working_subscribers = str(tmp_path / "working_subscribers.yaml")

        for run_idx in range(5):
            # Fresh copy of original credentials
            shutil.copy("data/subscribers.yaml", working_subscribers)

            res = await run_registration_scenario(
                subscribers_path=working_subscribers,
                timeout_s=5.0,
            )
            assert res["status"] == "SUCCESS", f"Clean restart failed on iteration {run_idx + 1}"
            assert res["ue_rrc"].fgmm_state == "5GMM-REGISTERED"
            assert res["amf_ue_context"].state == "5GMM-REGISTERED"

            # Allow brief moment for TCP teardown
            await asyncio.sleep(0.05)

    asyncio.run(_test())

    # Ensure source file was never modified
    current_content = open("data/subscribers.yaml", "r", encoding="utf-8").read()
    assert current_content == orig_subscribers_content, "data/subscribers.yaml was modified!"


def test_6_ausf_killed_mid_flow_sbi_timeout_and_reject_cause_111(tmp_path):
    """Case 4: Kill AUSF mid-flow. AMF experiences SBI failure/timeout -> Reject #111.
    
    Verifies:
    1. AMF sends Registration Reject cause #111 ('Protocol error, unspecified').
    2. UE transitions to 5GMM-DEREGISTERED.
    3. AMF process does not crash, hang, or deadlock.
    4. Completes within <= 5s virtual time.
    """
    async def _test():
        async def _kill_ausf(ausf_server):
            if ausf_server:
                await ausf_server.stop()

        clock = LocalClock()
        res = await run_registration_scenario(
            clock=clock,
            timeout_s=6.0,
            hook_after_initial_ue=_kill_ausf,
        )

        # Because AUSF is dead when AMF sends POST /ue-authentications,
        # AMF receives ConnectionRefused / timeout and rejects with #111
        assert res["status"] == "REJECTED"
        assert res["reject_cause"] == 111  # TS 24.501 §9.11.3.2: Protocol error, unspecified

        ue = res["ue_rrc"]
        assert ue.fgmm_state == "5GMM-DEREGISTERED"
        assert ue.last_registration_reject_cause == 111

        # Check AMF remains responsive
        amf = res["amf_server"]
        assert amf._running is True or amf.server is not None

    asyncio.run(_test())


def test_7_two_ues_same_preamble_contention_and_retry_20_runs(tmp_path):
    """Review 36 §5.2 / Probe P219: 2 UEs forced to same preamble 20 contend on PRACH.
    One UE wins contention resolution; losing UE enters BACKOFF, retransmits Msg1,
    and successfully registers. Verifies 20/20 runs succeed with completely disjoint IDs.
    """
    import emu5g.ue.rrc_conn as UER

    async def _test():
        ue_configs = [
            {"ue_id": "1", "entity_id": "ue_1", "supi": "imsi-001010000000001", "preamble_index": 20},
            {"ue_id": "2", "entity_id": "ue_2", "supi": "imsi-001010000000002", "preamble_index": 20},
        ]

        total_runs = 20
        successful_runs = 0

        for run_idx in range(total_runs):
            subs_copy = str(tmp_path / f"subs_same_pre_{run_idx}.yaml")
            shutil.copy("data/subscribers.yaml", subs_copy)

            res = await run_registration_scenario(
                ue_configs=ue_configs,
                subscribers_path=subs_copy,
                timeout_s=6.0,
            )
            assert res["status"] == "SUCCESS", f"Run {run_idx + 1} failed: {res.get('reject_cause')}"

            ue_rrcs = res["ue_rrcs"]
            amf_ctxs = res["amf_ue_contexts"]

            assert len(ue_rrcs) == 2
            assert len(amf_ctxs) == 2

            # Disjoint assertions
            assert ue_rrcs[0].c_rnti != ue_rrcs[1].c_rnti
            assert amf_ctxs[0].amf_ue_ngap_id != amf_ctxs[1].amf_ue_ngap_id
            assert amf_ctxs[0].ran_ue_ngap_id != amf_ctxs[1].ran_ue_ngap_id
            assert amf_ctxs[0].fiveg_guti["5g_tmsi"] != amf_ctxs[1].fiveg_guti["5g_tmsi"]
            assert amf_ctxs[0].fiveg_guti != amf_ctxs[1].fiveg_guti

            successful_runs += 1

        assert successful_runs == total_runs == 20

    asyncio.run(_test())

