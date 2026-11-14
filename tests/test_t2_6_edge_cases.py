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
            if getattr(u, "nas", None):
                assert u.nas.state == "5GMM-REGISTERED", "UE NAS layer must transition to 5GMM-REGISTERED"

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
    """Case 2b: Verify UDM logs mask the last 6 digits of SUPI and do not leak full identifier (Mutation K16)."""
    import logging
    from unittest.mock import AsyncMock, MagicMock
    from emu5g.udm.ueau import mask_supi, UdmServer

    test_supi = "imsi-001010000000001"
    masked = mask_supi(test_supi)
    assert masked == "imsi-001010000******"
    assert "000001" not in masked

    short_supi = "12345"
    assert mask_supi(short_supi) == "******"
    assert mask_supi(None) == "******"

    # UDM server logging verification (catches mutation K16)
    server = UdmServer("127.0.0.1", 8080, "data/subscribers.yaml")
    req = MagicMock()
    req.match_info = {"supiOrSuci": "imsi-001010000999999"}
    req.json = AsyncMock(return_value={"servingNetworkName": "5G:mnc001.mcc001.3gppnetwork.org"})
    with caplog.at_level(logging.INFO):
        resp = asyncio.run(server.generate_auth_data(req))
    assert resp.status == 404
    assert "999999" not in caplog.text, "Full SUPI digits must never appear in UDM logs"
    assert "imsi-001010000****** not found" in caplog.text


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


def test_6_ausf_killed_mid_flow_sbi_timeout_and_reject_cause_111():
    """Case 4: AUSF hangs / times out in virtual time -> Registration Reject cause #111.
    
    Verifies:
    1. AUSF accepts TCP connection but hangs (does not respond).
    2. AMF times out at 5000 ms virtual time and sends Registration Reject cause #111.
    3. UE 1 transitions to 5GMM-DEREGISTERED.
    4. After reject, the SAME AMF controller serves UE 2 successfully in the same run.
    """
    import socket
    from emu5g.amf.auth import AmfAuthController
    from emu5g.amf.ue_ctx import AmfUeContext
    from emu5g.ausf.ue_auth import AusfServer
    from emu5g.udm.ueau import UdmServer
    from emu5g.nas.fgmm import decode_registration_reject, decode_authentication_request

    async def _test():
        # 1. Hanging dummy server on 127.0.0.8:8089 (avoid colliding with default port 80)
        srv = socket.socket()
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("127.0.0.8", 8089))
        srv.listen(8)
        held = []
        connected_event = asyncio.Event()

        async def acceptor():
            loop = asyncio.get_running_loop()
            srv.setblocking(False)
            while True:
                try:
                    c, _ = await loop.sock_accept(srv)
                    held.append(c)
                    connected_event.set()
                except Exception:
                    return

        acc_task = asyncio.create_task(acceptor())

        clock = LocalClock()
        clock.on_tick(0)
        auth = AmfAuthController(clock=clock, ausf_url="http://127.0.0.8:8089")

        # UE 1: initiation with hanging AUSF
        ctx1 = AmfUeContext(amf_ue_ngap_id=1, ran_ue_ngap_id=1)
        ctx1.supi = "imsi-001010000000001"
        nas1 = []
        init_task1 = asyncio.create_task(
            auth.initiate_aka(ctx=ctx1, send_nas_callback=lambda p: nas1.append(p), mcc="001", mnc="01")
        )

        await connected_event.wait()
        # Advance virtual clock to 5000 ms timeout
        t_start = time.perf_counter()
        clock.on_tick(5000)

        res1 = await asyncio.wait_for(init_task1, timeout=1.0)
        t_elapsed = time.perf_counter() - t_start
        assert t_elapsed <= 1.0, f"Reject must arrive within 1.0 s of real time, took {t_elapsed:.2f} s"
        assert res1 is False, "AMF must reject initiation when AUSF times out"
        assert ctx1.state == "5GMM-DEREGISTERED"
        assert len(nas1) == 1
        dec_rej = decode_registration_reject(nas1[0])
        assert dec_rej["cause"] == 111, f"Expected reject cause #111, got {dec_rej['cause']}"

        # Feed reject PDU to UeNas to verify UE records the correct reject cause (catches K18)
        from emu5g.ue.nas import UeNas
        from emu5g.ue.usim import Usim
        ue_nas = UeNas(usim=Usim(supi="imsi-001010000000001", subscribers_path="data/subscribers.yaml"))
        ue_nas.handle_dl_nas(nas1[0])
        assert ue_nas.last_registration_reject_cause == 111, (
            f"UeNas must record reject cause #111, got {ue_nas.last_registration_reject_cause}"
        )

        # Clean up hanging server
        acc_task.cancel()
        for c in held:
            c.close()
        srv.close()

        # 2. Start real UDM and AUSF on port 8082
        udm = UdmServer(host="127.0.0.9", port=8080, subscribers_path="data/subscribers.yaml")
        await udm.start()
        real_ausf = AusfServer(host="127.0.0.8", port=8082, udm_url="http://127.0.0.9:8080")
        await real_ausf.start()
        auth.ausf_url = "http://127.0.0.8:8082"

        try:
            # UE 2 served on the SAME AMF controller
            ctx2 = AmfUeContext(amf_ue_ngap_id=2, ran_ue_ngap_id=2)
            ctx2.supi = "imsi-001010000000001"
            nas2 = []
            res2 = await auth.initiate_aka(ctx=ctx2, send_nas_callback=lambda p: nas2.append(p), mcc="001", mnc="01")
            assert res2 is True, "Same AMF controller must serve next UE successfully after reject"
            assert len(nas2) == 1
            dec_req = decode_authentication_request(nas2[0])
            assert len(dec_req["rand"]) == 16 and len(dec_req["autn"]) == 16
        finally:
            await real_ausf.stop()
            await udm.stop()

    asyncio.run(_test())


def test_8_secondary_ausf_fallback_success_mutation_k15():
    """Verify AMF falls back to secondary AUSF when primary is unreachable (Mutation K15)."""
    from emu5g.amf.auth import AmfAuthController
    from emu5g.amf.ue_ctx import AmfUeContext
    from emu5g.ausf.ue_auth import AusfServer
    from emu5g.udm.ueau import UdmServer

    async def _test():
        clock = LocalClock()
        clock.on_tick(0)
        udm = UdmServer(host="127.0.0.9", port=8080, subscribers_path="data/subscribers.yaml")
        await udm.start()
        sec_ausf = AusfServer(host="127.0.0.9", port=8081, udm_url="http://127.0.0.9:8080")
        await sec_ausf.start()

        evs = []
        auth = AmfAuthController(
            clock=clock,
            ausf_url="http://127.0.0.8:80",  # Primary is unreachable
            secondary_ausf_url="http://127.0.0.9:8081",  # Secondary is live
            trace_callback=evs.append,
        )
        ctx = AmfUeContext(amf_ue_ngap_id=1, ran_ue_ngap_id=1)
        ctx.supi = "imsi-001010000000001"
        nas_msgs = []
        try:
            ok = await auth.initiate_aka(ctx=ctx, send_nas_callback=lambda p: nas_msgs.append(p), mcc="001", mnc="01")
            assert ok is True, "AMF must succeed by falling back to secondary AUSF (catches K15)"
            assert len(nas_msgs) == 1
            # Check destination in trace event reflects secondary AUSF
            assert any(e.get("l4", {}).get("dst") == "127.0.0.9:8081" for e in evs), (
                "Trace event must record secondary AUSF destination 127.0.0.9:8081"
            )
        finally:
            await sec_ausf.stop()
            await udm.stop()

    asyncio.run(_test())


def test_9_sbi_client_real_timeout_behavioral_rejection(tmp_path):
    """Review 37 §5.1 / §5.3: AUSF accepts connection but does not reply.
    The virtual clock is NOT ticked. AMF must terminate via real-time safety net timeout
    and reject the UE with cause #111 (Protocol error, unspecified) (catches Mutation K19).
    """
    import socket
    from emu5g.amf.auth import AmfAuthController
    from emu5g.amf.ue_ctx import AmfUeContext
    from emu5g.nas.fgmm import decode_registration_reject

    async def _test():
        srv = socket.socket()
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("127.0.0.8", 8089))
        srv.listen(5)
        held = []

        async def acceptor():
            loop = asyncio.get_running_loop()
            srv.setblocking(False)
            while True:
                try:
                    c, _ = await loop.sock_accept(srv)
                    held.append(c)
                except Exception:
                    return

        acc_task = asyncio.create_task(acceptor())
        clock = LocalClock()  # Virtual clock is NEVER ticked
        auth = AmfAuthController(clock=clock, ausf_url="http://127.0.0.8:8089", sbi_real_timeout_s=5.0)
        ctx = AmfUeContext(amf_ue_ngap_id=1, ran_ue_ngap_id=1)
        ctx.supi = "imsi-001010000000001"
        nas_msgs = []

        try:
            # Without clock advancement, initiate_aka must finish in ~5.0 s real time via safety net timeout (< 10.0 s).
            # If K19 mutates timeout to 60.0 s, this wait_for will expire and raise TimeoutError (catches K19).
            ok = await asyncio.wait_for(
                auth.initiate_aka(ctx=ctx, send_nas_callback=lambda p: nas_msgs.append(p), mcc="001", mnc="01"),
                timeout=10.0,
            )
            assert ok is False, "AMF must fail authentication when AUSF hangs"
            assert ctx.state == "5GMM-DEREGISTERED", "UE context must return to 5GMM-DEREGISTERED"
            assert len(nas_msgs) == 1, "AMF must transmit Registration Reject"
            dec_rej = decode_registration_reject(nas_msgs[0])
            assert dec_rej["cause"] == 111, f"Expected reject cause #111, got {dec_rej['cause']}"
        finally:
            acc_task.cancel()
            for c in held:
                c.close()
            srv.close()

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

            # Verify that contention occurred and was resolved by retry (Review 37 §5.2)
            assert any(getattr(u, "had_contention_failure", False) for u in ue_rrcs), (
                "At least one UE must have detected contention resolution failure and retried successfully"
            )

            successful_runs += 1

        assert successful_runs == total_runs == 20

    asyncio.run(_test())


def test_10_scenario_pauses_clock_when_air_has_messages_in_flight(monkeypatch):
    """Review 38 §5.3 / Mutation L13:
    Verify that the registration scenario loop does not advance the virtual clock
    while Air medium has messages in flight.
    """
    from emu5g.radio.air import AirProcess
    from emu5g.scenarios.registration import run_registration_scenario

    async def _test():
        orig_has = AirProcess.has_messages_in_flight
        active_in_flight = False

        def spy_has_messages(self):
            if active_in_flight:
                return True
            return orig_has(self)

        monkeypatch.setattr(AirProcess, "has_messages_in_flight", spy_has_messages)

        clock = LocalClock()
        recorded_ticks = []
        orig_on_tick = clock.on_tick

        def spy_on_tick(ts):
            recorded_ticks.append(ts)
            return orig_on_tick(ts)

        clock.on_tick = spy_on_tick

        air_in_flight_tested = False
        ticks_during_flight = -1
        hold_task = None

        async def _hold_in_flight():
            nonlocal active_in_flight, ticks_during_flight
            active_in_flight = True
            count_start = len(recorded_ticks)
            await asyncio.sleep(0.08)
            ticks_during_flight = len(recorded_ticks) - count_start
            active_in_flight = False

        def _trace(event):
            nonlocal air_in_flight_tested, hold_task
            if event.get("name") == "InitialUEMessage" and not air_in_flight_tested:
                air_in_flight_tested = True
                hold_task = asyncio.create_task(_hold_in_flight())

        res = await run_registration_scenario(
            clock=clock,
            trace_callback=_trace,
            timeout_s=6.0,
        )
        if hold_task:
            await hold_task
        assert res["status"] == "SUCCESS"
        assert air_in_flight_tested is True, "Test must have triggered the in-flight check"
        assert ticks_during_flight == 0, (
            f"Scenario loop advanced clock {ticks_during_flight} times while Air had messages in flight! (Catches L13)"
        )

    asyncio.run(_test())


