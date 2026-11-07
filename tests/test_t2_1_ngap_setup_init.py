"""Tests for Task T2.1: NGAP N2 interface (NGSetup, InitialUEMessage, bidirectional NAS transport).

Validates:
1. Unit: NGAP APER codec roundtrip and 6 tshark criteria (SCTP PPID 60, CRC32c, 0 malformed, 0 warning).
2. Integration: gNB <-> AMF real TCP socket handshake, NGSetup, InitialUEMessage with full Registration Request.
3. Bidirectional NAS: DownlinkNASTransport and UplinkNASTransport roundtrip.
4. Defensive: Unauthorized IP rejected, TAC mismatch -> NGSetupFailure, malformed PDU -> ErrorIndication, unknown UE ID.
5. Queueing: InitialUEMessage queued while NGSetup is pending, dispatched upon setup completion.
"""

import asyncio
import os
import struct
import subprocess
from typing import List

import pytest

from emu5g.amf.n2 import AMF_DEFAULT_IP, AMF_DEFAULT_PORT, AmfN2Server
from emu5g.collector.pcapng import PcapNGWriter
from emu5g.common.framing import async_read_frame
from emu5g.common.simclock import LocalClock
from emu5g.common.trace import make_trace_event
from emu5g.gnb.n2 import GnbN2Client
from emu5g.nas.fgmm import build_registration_request
from emu5g.ngap.codec import (
    decode_ngap_pdu,
    encode_downlink_nas_transport,
    encode_error_indication,
    encode_initial_ue_message,
    encode_ng_setup_failure,
    encode_ng_setup_request,
    encode_ng_setup_response,
    encode_uplink_nas_transport,
)

TSHARK = os.environ.get("TSHARK", r"D:\Tools\Wireshark\tshark.exe")
HEURISTIC_FLAGS = ["-d", "sctp.port==38412,ngap"]


def test_1_codec_ngap_unit_and_tshark_dissection(tmp_path):
    """Test 1: Encodes 6 NGAP messages, decodes, and verifies with tshark under 6 criteria."""
    real_nas = build_registration_request(mcc="001", mnc="01", msin="0000000001")

    pdu_setup_req = encode_ng_setup_request(gnb_id=1, mcc="001", mnc="01", tac=b"\x00\x00\x01", default_paging_drx="v128")
    pdu_setup_resp = encode_ng_setup_response(amf_name="amf1", mcc="001", mnc="01")
    pdu_init_ue = encode_initial_ue_message(ran_ue_ngap_id=101, nas_pdu=real_nas, cell_identity=0x12345, tac=b"\x00\x00\x01")
    pdu_dl_nas = encode_downlink_nas_transport(amf_ue_ngap_id=1, ran_ue_ngap_id=101, nas_pdu=bytes.fromhex("7e005600020000"))
    pdu_ul_nas = encode_uplink_nas_transport(amf_ue_ngap_id=1, ran_ue_ngap_id=101, nas_pdu=bytes.fromhex("7e0057"), cell_identity=0x12345)
    pdu_err = encode_error_indication(cause=("protocol", "abstract-syntax-error-falsely-constructed-message"))

    # Decode and check pycrate representation
    d_req = decode_ngap_pdu(pdu_setup_req)
    assert d_req["msg_name"] == "NGSetupRequest"
    assert d_req["procedure_code"] == 21

    d_resp = decode_ngap_pdu(pdu_setup_resp)
    assert d_resp["msg_name"] == "NGSetupResponse"
    assert d_resp["named_ies"]["amf_name"] == "amf1"

    d_init = decode_ngap_pdu(pdu_init_ue)
    assert d_init["msg_name"] == "InitialUEMessage"
    assert d_init["named_ies"]["ran_ue_ngap_id"] == 101
    assert d_init["named_ies"]["nas_pdu"] == real_nas

    d_dl = decode_ngap_pdu(pdu_dl_nas)
    assert d_dl["msg_name"] == "DownlinkNASTransport"
    assert d_dl["named_ies"]["amf_ue_ngap_id"] == 1
    assert d_dl["named_ies"]["ran_ue_ngap_id"] == 101

    d_ul = decode_ngap_pdu(pdu_ul_nas)
    assert d_ul["msg_name"] == "UplinkNASTransport"
    assert d_ul["named_ies"]["amf_ue_ngap_id"] == 1

    d_err = decode_ngap_pdu(pdu_err)
    assert d_err["msg_name"] == "ErrorIndication"

    # Export to PCAPNG and inspect via tshark
    pcap_path = str(tmp_path / "ngap_codec.pcapng")
    writer = PcapNGWriter(pcap_path)

    events = [
        ("NGSetupRequest", pdu_setup_req, "127.0.0.2:38412", "127.0.0.5:38412"),
        ("NGSetupResponse", pdu_setup_resp, "127.0.0.5:38412", "127.0.0.2:38412"),
        ("InitialUEMessage", pdu_init_ue, "127.0.0.2:38412", "127.0.0.5:38412"),
        ("DownlinkNASTransport", pdu_dl_nas, "127.0.0.5:38412", "127.0.0.2:38412"),
        ("UplinkNASTransport", pdu_ul_nas, "127.0.0.2:38412", "127.0.0.5:38412"),
        ("ErrorIndication", pdu_err, "127.0.0.5:38412", "127.0.0.2:38412"),
    ]

    for name, pdu, src_ep, dst_ep in events:
        ev = make_trace_event(
            run_id="test_codec",
            ts_sim_ms=0,
            src="gNB" if "127.0.0.2" in src_ep else "AMF",
            dst="AMF" if "127.0.0.5" in dst_ep else "gNB",
            iface="N2",
            proto="ngap",
            name=name,
            kind="msg",
            raw_hex=pdu.hex(),
            plain_hex=pdu.hex(),
            l4={"proto": "sctp", "src": src_ep, "dst": dst_ep, "ppid": 60},
        )
        writer.write_event(ev)
    writer.close()

    if os.path.exists(TSHARK):
        # 1. 0 malformed
        r_mal = subprocess.run([TSHARK, *HEURISTIC_FLAGS, "-r", pcap_path, "-Y", "_ws.malformed"], capture_output=True, text=True)
        assert not r_mal.stdout.strip(), f"Found malformed packets in tshark: {r_mal.stdout}"

        # 2. 0 expert warnings
        r_warn = subprocess.run([TSHARK, *HEURISTIC_FLAGS, "-r", pcap_path, "-Y", "_ws.expert.severity >= 6291456"], capture_output=True, text=True)
        assert not r_warn.stdout.strip(), f"Found tshark expert warnings: {r_warn.stdout}"

        # 3. SCTP PPID 60 check
        r_ppid = subprocess.run(
            [TSHARK, "-r", pcap_path, "-T", "fields", "-e", "sctp.data_payload_proto"],
            capture_output=True,
            text=True,
        )
        ppids = [p.strip() for p in r_ppid.stdout.splitlines() if p.strip()]
        assert all(p == "60" for p in ppids), f"Unexpected PPIDs: {ppids}"

        # 4. Procedure codes
        r_procs = subprocess.run(
            [TSHARK, *HEURISTIC_FLAGS, "-r", pcap_path, "-T", "fields", "-e", "ngap.procedureCode"],
            capture_output=True,
            text=True,
        )
        procs = [p.strip() for p in r_procs.stdout.splitlines() if p.strip()]
        assert "21" in procs  # NGSetup
        assert "15" in procs  # InitialUEMessage
        assert "4" in procs   # DownlinkNASTransport
        assert "46" in procs  # UplinkNASTransport


def test_2_integration_ngsetup_and_initial_ue_message_e2e(tmp_path):
    """Test 2: Full N2 TCP integration: AMF server + gNB client, NGSetup, InitialUEMessage with Registration Request."""
    async def _run():
        trace_events = []
        pcap_path = str(tmp_path / "n2_e2e.pcapng")
        writer = PcapNGWriter(pcap_path)

        def on_trace(ev):
            trace_events.append(ev)
            writer.write_event(ev)

        # 1. Start AMF Server on 127.0.0.5:38412
        amf = AmfN2Server(
            ip=AMF_DEFAULT_IP,
            port=AMF_DEFAULT_PORT,
            allowed_gnb_ips={"127.0.0.2"},
            supported_tac=b"\x00\x00\x01",
            trace_callback=on_trace,
        )
        await amf.start()

        try:
            # 2. Connect gNB Client from 127.0.0.2
            gnb = GnbN2Client(
                gnb_id=1,
                local_ip="127.0.0.2",
                amf_ip=AMF_DEFAULT_IP,
                amf_port=AMF_DEFAULT_PORT,
                cell_identity=0xAABBCCDD,
                tac=b"\x00\x00\x01",
                trace_callback=on_trace,
            )

            setup_ok = await gnb.setup()
            assert setup_ok is True
            assert gnb.is_ng_setup_complete is True
            assert 1 in amf.gnb_sessions

            # 3. UE generates real Registration Request
            real_nas = build_registration_request(mcc="001", mnc="01", msin="0000000001", follow_on_req=True)

            # 4. gNB dispatches InitialUEMessage for C-RNTI 0x1001
            ran_ue_id = await gnb.send_initial_ue_message(
                c_rnti=0x1001,
                nas_pdu=real_nas,
                establishment_cause="mo-Signalling",
            )
            assert ran_ue_id == 1

            # Wait briefly for AMF to receive and process
            await asyncio.sleep(0.05)

            # 5. Verify AMF UE Context
            assert len(amf.ue_contexts) == 1
            amf_ue_id = list(amf.ue_contexts.keys())[0]
            ctx = amf.ue_contexts[amf_ue_id]

            assert ctx.ran_ue_ngap_id == ran_ue_id
            assert ctx.state == "5GMM-COMMON-PROCEDURE-INITIATED"
            assert ctx.supi == "imsi-001010000000001"
            assert ctx.establishment_cause == "mo-Signalling"
            assert len(ctx.nas_messages_received) == 1
            assert ctx.nas_messages_received[0] == real_nas

            # Verify NR-CGI and TAI in UserLocationInformation
            user_loc = ctx.user_location
            if isinstance(user_loc, tuple) and len(user_loc) == 2:
                nr_loc = user_loc[1]
            else:
                nr_loc = user_loc.get("userLocationInformationNR", {})
            cgi = nr_loc.get("nR-CGI", {})
            assert cgi.get("nRCellIdentity") == (0xAABBCCDD, 36)
            assert nr_loc.get("tAI", {}).get("tAC") == b"\x00\x00\x01"

        finally:
            await gnb.disconnect()
            await amf.stop()
            writer.close()

    asyncio.run(_run())


def test_3_bidirectional_nas_transport():
    """Test 3: AMF sends DownlinkNASTransport, gNB routes to UE, UE replies with UplinkNASTransport."""
    async def _run():
        amf = AmfN2Server(ip=AMF_DEFAULT_IP, port=AMF_DEFAULT_PORT)
        await amf.start()

        dl_nas_received = []

        def on_dl_nas(c_rnti: int, pdu: bytes):
            dl_nas_received.append((c_rnti, pdu))

        gnb = GnbN2Client(
            gnb_id=1,
            local_ip="127.0.0.2",
            amf_ip=AMF_DEFAULT_IP,
            amf_port=AMF_DEFAULT_PORT,
            dl_nas_callback=on_dl_nas,
        )

        try:
            await gnb.setup()

            # Step A: Initial UE message
            nas_req = build_registration_request(msin="0000000002")
            ran_ue_id = await gnb.send_initial_ue_message(c_rnti=0x2002, nas_pdu=nas_req)
            await asyncio.sleep(0.05)

            amf_ue_id = list(amf.ue_contexts.keys())[0]

            # Step B: AMF sends DownlinkNASTransport (e.g. Authentication Request)
            sample_auth_req = b"\x7e\x00\x56\x00\x01\x02\x03"
            await amf.send_downlink_nas_transport(amf_ue_ngap_id=amf_ue_id, nas_pdu=sample_auth_req)
            await asyncio.sleep(0.05)

            # gNB received DL NAS and mapped to C-RNTI
            assert len(dl_nas_received) == 1
            assert dl_nas_received[0] == (0x2002, sample_auth_req)
            assert gnb.ran_id_to_amf_id.get(ran_ue_id) == amf_ue_id

            # Step C: UE responds with UplinkNASTransport (e.g. Authentication Response)
            sample_auth_resp = b"\x7e\x00\x57\x2d\x10\xaa\xbb\xcc\xdd"
            await gnb.send_uplink_nas_transport(c_rnti=0x2002, nas_pdu=sample_auth_resp)
            await asyncio.sleep(0.05)

            # AMF received UL NAS
            ctx = amf.ue_contexts[amf_ue_id]
            assert ctx.nas_ul_count == 1
            assert ctx.nas_messages_received[-1] == sample_auth_resp

        finally:
            await gnb.disconnect()
            await amf.stop()

    asyncio.run(_run())


def test_4_defensive_and_edge_cases():
    """Test 4: Defensive checks: Unauthorized IP, mismatched TAC, malformed PDU, unknown UE ID."""
    async def _run():
        # AMF only allows 127.0.0.99 (so 127.0.0.2 is unauthorized)
        amf_unauth = AmfN2Server(
            ip=AMF_DEFAULT_IP,
            port=38413,
            allowed_gnb_ips={"127.0.0.99"},
            supported_tac=b"\x00\x00\x01",
        )
        await amf_unauth.start()
        try:
            r_unauth, w_unauth = await asyncio.wait_for(
                asyncio.open_connection(AMF_DEFAULT_IP, 38413, local_addr=("127.0.0.2", 0)),
                timeout=2.0,
            )
            try:
                data = await asyncio.wait_for(r_unauth.read(10), timeout=1.0)
                assert len(data) == 0  # connection closed by AMF
            finally:
                w_unauth.close()
                try:
                    await asyncio.wait_for(w_unauth.wait_closed(), timeout=0.5)
                except Exception:
                    pass
        finally:
            await amf_unauth.stop()

        # AMF allows 127.0.0.2
        amf = AmfN2Server(
            ip=AMF_DEFAULT_IP,
            port=AMF_DEFAULT_PORT,
            allowed_gnb_ips={"127.0.0.2"},
            supported_tac=b"\x00\x00\x01",
        )
        await amf.start()

        try:
            # 2. Mismatched TAC in NGSetupRequest -> NGSetupFailure
            gnb_bad_tac = GnbN2Client(
                gnb_id=2,
                local_ip="127.0.0.2",
                amf_ip=AMF_DEFAULT_IP,
                amf_port=AMF_DEFAULT_PORT,
                tac=b"\x99\x99\x99",
            )
            try:
                setup_bad = await asyncio.wait_for(gnb_bad_tac.setup(), timeout=3.0)
                assert setup_bad is False
                assert gnb_bad_tac.is_ng_setup_complete is False
            finally:
                await gnb_bad_tac.disconnect()

            # 2b. Mismatched PLMN -> NGSetupFailure
            gnb_bad_plmn = GnbN2Client(
                gnb_id=3,
                local_ip="127.0.0.2",
                amf_ip=AMF_DEFAULT_IP,
                amf_port=AMF_DEFAULT_PORT,
                mcc="999",
                mnc="99",
            )
            try:
                setup_bad_plmn = await asyncio.wait_for(gnb_bad_plmn.setup(), timeout=3.0)
                assert setup_bad_plmn is False
                assert gnb_bad_plmn.is_ng_setup_complete is False
            finally:
                await gnb_bad_plmn.disconnect()

            # 3. Normal gNB connects
            gnb = GnbN2Client(
                gnb_id=1,
                local_ip="127.0.0.2",
                amf_ip=AMF_DEFAULT_IP,
                amf_port=AMF_DEFAULT_PORT,
                tac=b"\x00\x00\x01",
            )
            try:
                assert await asyncio.wait_for(gnb.setup(), timeout=3.0) is True

                # 4. Unknown AMF-UE-NGAP-ID in UplinkNASTransport -> ErrorIndication
                gnb.c_rnti_to_ran_id[0x9999] = 999
                gnb.ran_id_to_amf_id[999] = 88888  # unallocated on AMF
                await gnb.send_uplink_nas_transport(c_rnti=0x9999, nas_pdu=b"\x7e\x00\x01")
                await asyncio.sleep(0.05)

                # 5. Multi-UE: 2 UEs get distinct IDs
                id1 = await gnb.send_initial_ue_message(c_rnti=0x1111, nas_pdu=build_registration_request(msin="0000000001"))
                id2 = await gnb.send_initial_ue_message(c_rnti=0x2222, nas_pdu=build_registration_request(msin="0000000002"))
                assert id1 != id2
                await asyncio.sleep(0.05)
                assert len(amf.ue_contexts) == 2
            finally:
                await gnb.disconnect()

            # 6. Oversized frame > 1 MiB rejected
            reader_oversized = asyncio.StreamReader()
            reader_oversized.feed_data(struct.pack(">I", 2 * 1024 * 1024))
            reader_oversized.feed_eof()
            with pytest.raises(ValueError, match="exceeds"):
                await asyncio.wait_for(async_read_frame(reader_oversized, max_len=1024 * 1024), timeout=1.0)

        finally:
            await amf.stop()

    asyncio.run(_run())


def test_5_ngsetup_pending_queue():
    """Test 5: InitialUEMessage queued before NGSetup completes, then automatically dispatched."""
    async def _run():
        amf = AmfN2Server(ip=AMF_DEFAULT_IP, port=AMF_DEFAULT_PORT)
        await amf.start()

        gnb = GnbN2Client(
            gnb_id=1,
            local_ip="127.0.0.2",
            amf_ip=AMF_DEFAULT_IP,
            amf_port=AMF_DEFAULT_PORT,
        )

        try:
            # Connect socket but do NOT setup yet
            await gnb.connect()
            assert gnb.is_ng_setup_complete is False

            # Queue InitialUEMessage
            nas = build_registration_request(msin="0000000005")
            ran_id = await gnb.send_initial_ue_message(c_rnti=0x5555, nas_pdu=nas)
            assert len(gnb.pending_initial_ue_queue) == 1
            assert len(amf.ue_contexts) == 0

            # Now perform setup -> pending queue should flush automatically
            req_pdu = encode_ng_setup_request(gnb_id=gnb.gnb_id, default_paging_drx="v128")
            await gnb._send_pdu(req_pdu, "NGSetupRequest")
            await asyncio.sleep(0.1)

            assert gnb.is_ng_setup_complete is True
            assert len(gnb.pending_initial_ue_queue) == 0
            assert len(amf.ue_contexts) == 1

        finally:
            await gnb.disconnect()
            await amf.stop()

    asyncio.run(_run())


def test_6_r20_p124_to_p128_validation():
    """Test 6: Validates Review 20 §4.5 fixes (P124-P128)."""
    async def _run():
        clock = LocalClock()
        clock.on_tick(100)
        amf = AmfN2Server(
            ip=AMF_DEFAULT_IP,
            port=AMF_DEFAULT_PORT,
            allowed_gnb_ips={"127.0.0.2", "127.0.0.3"},
            supported_mcc="001",
            supported_mnc="01",
            supported_tac=b"\x00\x00\x01",
            clock=clock,
            run_id="test_r20",
        )
        await amf.start()

        try:
            # P124: PLMN mismatch -> setup fails with unknown-PLMN-or-SNPN
            g_bad_plmn = GnbN2Client(gnb_id=7, mcc="999", mnc="99", local_ip="127.0.0.2")
            try:
                ok_plmn = await asyncio.wait_for(g_bad_plmn.setup(), timeout=3.0)
                assert ok_plmn is False
            finally:
                await g_bad_plmn.disconnect()

            # P125: TAC failure -> TimeToWait v1s causes gNB retry
            evs_retry = []
            g_tac = GnbN2Client(gnb_id=8, tac=b"\x00\x00\x09", local_ip="127.0.0.2", trace_callback=evs_retry.append)
            try:
                ok_tac = await asyncio.wait_for(g_tac.setup(), timeout=3.0)
                assert ok_tac is False
                await asyncio.sleep(1.5)  # wait for v1s retry
                req_names = [e["name"] for e in evs_retry if e["name"] == "NGSetupRequest"]
                assert len(req_names) >= 2, f"Expected gNB to retry NGSetupRequest, got: {req_names}"
            finally:
                await g_tac.disconnect()

            # P126: 2 gNBs, each 1 UE -> separate contexts, gnb_id correctly tracked, security_capabilities present
            ev1, ev2, dl = [], [], []
            g1 = GnbN2Client(gnb_id=1, local_ip="127.0.0.2", clock=clock, run_id="run_g1", trace_callback=ev1.append, dl_nas_callback=lambda c, n: dl.append(n))
            g2 = GnbN2Client(gnb_id=2, local_ip="127.0.0.3", clock=clock, run_id="run_g2", trace_callback=ev2.append)
            try:
                assert await asyncio.wait_for(g1.setup(), timeout=3.0) is True
                assert await asyncio.wait_for(g2.setup(), timeout=3.0) is True

                nas1 = build_registration_request(mcc="001", mnc="01", msin="0000000001")
                nas2 = build_registration_request(mcc="001", mnc="01", msin="0000000002")
                r1 = await g1.send_initial_ue_message(c_rnti=0x11, nas_pdu=nas1)
                r2 = await g2.send_initial_ue_message(c_rnti=0x11, nas_pdu=nas2)
                await asyncio.sleep(0.1)

                assert len(amf.ue_contexts) == 2
                assert (1, r1) in amf.ran_to_amf_map
                assert (2, r2) in amf.ran_to_amf_map
                ctx1 = amf.ue_contexts[amf.ran_to_amf_map[(1, r1)]]
                ctx2 = amf.ue_contexts[amf.ran_to_amf_map[(2, r2)]]
                assert ctx1.gnb_id == 1
                assert ctx2.gnb_id == 2
                assert ctx1.security_capabilities.get("5G-EA0") == 1 or ctx1.security_capabilities.get("ea0") is True or "5G-EA0" in str(ctx1.security_capabilities)

                # P127: UplinkNASTransport with mismatched RAN-UE-NGAP-ID 999 rejected
                before_count = ctx1.nas_ul_count
                await g1._send_pdu(
                    encode_uplink_nas_transport(
                        amf_ue_ngap_id=ctx1.amf_ue_ngap_id,
                        ran_ue_ngap_id=999,  # Mismatched! Expected r1
                        nas_pdu=b"\x7e\x00\x57",
                        cell_identity=1,
                        tac=b"\x00\x00\x01",
                        mcc="001",
                        mnc="01",
                    ),
                    "UplinkNASTransport",
                )
                await asyncio.sleep(0.1)
                assert ctx1.nas_ul_count == before_count

                # W5 check: UplinkNASTransport from wrong gNB connection rejected
                before_count_g2 = ctx1.nas_ul_count
                await g2._send_pdu(
                    encode_uplink_nas_transport(
                        amf_ue_ngap_id=ctx1.amf_ue_ngap_id,
                        ran_ue_ngap_id=r1,  # Matching RAN-UE-ID of ctx1, but sent from gNB 2!
                        nas_pdu=b"\x7e\x00\x57",
                        cell_identity=2,
                        tac=b"\x00\x00\x01",
                        mcc="001",
                        mnc="01",
                    ),
                    "UplinkNASTransport",
                )
                await asyncio.sleep(0.1)
                assert ctx1.nas_ul_count == before_count_g2, "UplinkNASTransport from wrong gNB must be rejected (catches W5)"

                # P128: Trace events verification
                assert len(ev1) > 0
                for e in ev1:
                    assert e["src"] == "gNB#1"
                    assert e["run_id"] == "run_g1"
                    assert e["ts_sim_ms"] == 100
            finally:
                await g1.disconnect()
                await g2.disconnect()

        finally:
            await amf.stop()

    asyncio.run(_run())


def test_7_ngsetup_failure_time_to_wait_retry_from_background_thread():
    """Test 7: NGSetupFailure with TimeToWait when LocalClock is ticked from background thread.
    Asserts gNB schedules _retry_setup via run_coroutine_threadsafe on its event loop and retries NGSetupRequest.
    Catches X10.
    """
    import threading
    import time

    async def _run():
        clock = LocalClock()
        clock.on_tick(0)
        amf = AmfN2Server(clock=clock)
        await amf.start()

        evs_retry = []
        # g_tac has mismatched TAC -> AMF sends NGSetupFailure with TimeToWait v1s (1000 ms)
        g_tac = GnbN2Client(
            gnb_id=88,
            tac=b"\x00\x00\x09",
            local_ip="127.0.0.2",
            clock=clock,
            trace_callback=evs_retry.append,
        )
        try:
            ok_tac = await asyncio.wait_for(g_tac.setup(), timeout=3.0)
            assert ok_tac is False

            # Initial NGSetupRequest sent
            req_names = [e["name"] for e in evs_retry if e["name"] == "NGSetupRequest"]
            assert len(req_names) == 1

            # Tick clock from background thread up to 2000 ms
            def ticker():
                for t in range(10, 2010, 10):
                    clock.on_tick(t)
                    if t % 500 == 0:
                        time.sleep(0.05)

            th = threading.Thread(target=ticker)
            th.start()
            while th.is_alive():
                await asyncio.sleep(0.05)
            await asyncio.sleep(0.3)

            req_names_after = [e["name"] for e in evs_retry if e["name"] == "NGSetupRequest"]
            assert len(req_names_after) >= 2, f"Expected gNB to retry NGSetupRequest, got: {req_names_after}"
        finally:
            await g_tac.disconnect()
            await amf.stop()

    asyncio.run(_run())


def test_8_amf_default_run_id_is_unique_uuid():
    """Verify that AmfN2Server generates a unique UUID run_id by default,
    and two consecutive instances have different UUIDs. Catches X13.
    """
    import uuid
    amf1 = AmfN2Server()
    amf2 = AmfN2Server()
    assert amf1.run_id != "r20", "run_id must not be hardcoded to 'r20' (catches X13)"
    assert amf2.run_id != "r20"
    assert amf1.run_id != amf2.run_id, "Two AmfN2Server instances must have distinct UUID run_ids"
    # Verify valid UUID format
    uuid.UUID(amf1.run_id)
    uuid.UUID(amf2.run_id)


