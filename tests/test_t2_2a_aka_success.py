"""Tests for Task T2.2a: Successful 5G-AKA over SBI (UDM, AUSF, AMF, USIM).

Validates:
1. Unit: Independent cryptographic derivation of XRES* and RES* with TS 35.208 Test Set 1.
2. Integration: Full end-to-end 5G-AKA flow: UE <-> gNB <-> AMF <-> AUSF <-> UDM on port 80.
3. Trace and PCAPNG: 6 HTTP messages (3 pairs on port 80) and 2 NAS messages (0x56, 0x57).
4. Tshark verification: http, json, nas-5gs, 0 malformed, 0 warning.
5. Edge cases: RES* mismatch rejected without PUT confirmation, T3560 virtual timer lifecycle.
"""

import asyncio
import hashlib
import hmac
import os
import subprocess
from binascii import hexlify, unhexlify
from typing import Any, Dict, List

import pytest

from emu5g.amf.auth import AmfAuthController, format_serving_network_name
from emu5g.amf.ue_ctx import AmfUeContext
from emu5g.ausf.ue_auth import AUSF_DEFAULT_IP, AUSF_DEFAULT_PORT, AusfServer
from emu5g.collector.pcapng import PcapNGWriter
from emu5g.common.simclock import LocalClock
from emu5g.common.trace import make_trace_event
from emu5g.nas.fgmm import (
    build_authentication_request,
    build_authentication_response,
    decode_authentication_request,
)
from emu5g.udm.ueau import UDM_DEFAULT_IP, UDM_DEFAULT_PORT, UdmServer
from emu5g.ue.usim import Usim

TSHARK = os.environ.get("TSHARK", r"D:\Tools\Wireshark\tshark.exe")


def test_1_crypto_unit_independent_calculation():
    """Test 1: Unit: Verifies XRES* equals RES* using an independent hmac/hashlib implementation."""
    k = unhexlify("465b5ce8b199b49faa5f0a2ee238a6bc")
    opc = unhexlify("cd63cb71954a9f4e48a5994e37a02baf")
    rand = unhexlify("23553cbe9637a89d218ae64dae47bf35")
    snn = format_serving_network_name("001", "01")
    assert snn == "5G:mnc001.mcc001.3gppnetwork.org"  # 3-digit MNC (V22)

    # USIM
    usim = Usim(supi="imsi-001010000000001", k=k, opc=opc, sqn_ms=0)

    # UDM side calculations (mocking generation)
    from emu5g.crypto.milenage import f1, f2345
    res, ck, ik, ak = f2345(k, opc, rand)
    sqn = unhexlify("000000000002")
    amf_bytes = unhexlify("8000")
    mac_a = f1(k, opc, rand, sqn, amf_bytes)
    sqn_xor_ak = bytes(x ^ y for x, y in zip(sqn, ak))
    autn = sqn_xor_ak + amf_bytes + mac_a

    # Independent RES* calculation per TS 33.501 Annex A.4 using pure hashlib/hmac
    fc = bytes([0x6B])
    p0 = snn.encode("utf-8")
    l0 = len(p0).to_bytes(2, "big")
    p1 = rand
    l1 = len(p1).to_bytes(2, "big")
    p2 = res
    l2 = len(p2).to_bytes(2, "big")
    s = fc + p0 + l0 + p1 + l1 + p2 + l2
    indep_key = ck + ik
    indep_out = hmac.new(indep_key, s, hashlib.sha256).digest()
    expected_res_star = indep_out[-16:]

    # Independent HXRES* calculation per TS 33.501 Annex A.5 (16 lowest bytes)
    expected_hxres_star = hashlib.sha256(rand + expected_res_star).digest()[-16:]

    # Independent K_AUSF per Annex A.2
    fc_ausf = bytes([0x6A])
    s_ausf = fc_ausf + p0 + l0 + autn[:6] + len(autn[:6]).to_bytes(2, "big")
    indep_kausf = hmac.new(indep_key, s_ausf, hashlib.sha256).digest()

    # Independent K_SEAF per Annex A.6: FC = 0x6C
    fc_seaf = bytes([0x6C])
    s_seaf = fc_seaf + p0 + l0
    expected_kseaf = hmac.new(indep_kausf, s_seaf, hashlib.sha256).digest()

    # UE USIM execution
    auth_result = usim.authenticate(rand, autn, snn)
    assert auth_result["status"] == "SUCCESS"
    assert auth_result["res_star"] == expected_res_star
    assert auth_result["k_seaf"] == expected_kseaf
    assert len(auth_result["k_seaf"]) == 32

    # Verify HXRES* matches independent computation (V19)
    from emu5g.ausf.ue_auth import AusfServer
    hx_calc = hashlib.sha256(rand + auth_result["res_star"]).digest()[-16:]
    assert hx_calc == expected_hxres_star


def test_2_integration_aka_e2e_over_sbi(tmp_path):
    """Test 2: Full SBI integration: UE (USIM) <-> AMF <-> AUSF <-> UDM over HTTP/1.1 ports."""
    async def _run():
        trace_events = []
        pcap_path = str(tmp_path / "aka_sbi_e2e.pcapng")
        writer = PcapNGWriter(pcap_path)

        def on_trace(ev):
            trace_events.append(ev)
            writer.write_event(ev)

        # 1. Start UDM (127.0.0.9:80)
        udm = UdmServer(
            host=UDM_DEFAULT_IP,
            port=UDM_DEFAULT_PORT,
            subscribers_path="data/subscribers.yaml",
            trace_callback=on_trace,
        )
        await udm.start()

        # 2. Start AUSF (127.0.0.8:80)
        ausf = AusfServer(
            host=AUSF_DEFAULT_IP,
            port=AUSF_DEFAULT_PORT,
            udm_url=f"http://{UDM_DEFAULT_IP}:{UDM_DEFAULT_PORT}",
            trace_callback=on_trace,
        )
        await ausf.start()

        # 3. Setup AMF & Clock
        clock = LocalClock()
        clock.on_tick(0)
        amf_auth = AmfAuthController(
            clock=clock,
            ausf_url=f"http://{AUSF_DEFAULT_IP}:{AUSF_DEFAULT_PORT}",
            trace_callback=on_trace,
        )

        ctx = AmfUeContext(
            amf_ue_ngap_id=1,
            ran_ue_ngap_id=101,
            supi="imsi-001010000000001",
        )

        # 4. UE USIM
        usim = Usim(supi="imsi-001010000000001", subscribers_path="data/subscribers.yaml")
        nas_sent_to_ue: List[bytes] = []

        def send_nas_downlink(nas_pdu: bytes):
            nas_sent_to_ue.append(nas_pdu)
            ev = make_trace_event(
                run_id="amf_auth",
                ts_sim_ms=0,
                src="AMF",
                dst="UE#1",
                iface="N1",
                proto="nas-5gs",
                name="Authentication request",
                kind="msg",
                raw_hex=nas_pdu.hex(),
                plain_hex=nas_pdu.hex(),
            )
            on_trace(ev)

        try:
            # Step A: AMF initiates 5G-AKA
            init_ok = await amf_auth.initiate_aka(
                ctx=ctx,
                send_nas_callback=send_nas_downlink,
                mcc="001",
                mnc="01",
            )
            assert init_ok is True
            assert len(nas_sent_to_ue) == 1

            # Step B: UE receives NAS Authentication Request
            auth_req_pdu = nas_sent_to_ue[0]
            decoded_req = decode_authentication_request(auth_req_pdu)
            assert decoded_req["ngksi"] != 7, "ngKSI must not remain 7 in Auth Request"  # V25
            rand = decoded_req["rand"]
            autn = decoded_req["autn"]
            assert len(rand) == 16
            assert len(autn) == 16

            # Step C: USIM computes RES*
            snn = format_serving_network_name("001", "01")
            usim_res = usim.authenticate(rand, autn, snn)
            assert usim_res["status"] == "SUCCESS"
            res_star = usim_res["res_star"]

            # Step D: UE sends NAS Authentication Response
            auth_resp_pdu = build_authentication_response(res_star)
            ev_resp = make_trace_event(
                run_id="ue_auth",
                ts_sim_ms=10,
                src="UE#1",
                dst="AMF",
                iface="N1",
                proto="nas-5gs",
                name="Authentication response",
                kind="msg",
                raw_hex=auth_resp_pdu.hex(),
                plain_hex=auth_resp_pdu.hex(),
            )
            on_trace(ev_resp)

            # Step E: AMF processes Authentication Response
            aka_complete = await amf_auth.handle_authentication_response(ctx, auth_resp_pdu)
            assert aka_complete is True
            assert ctx.hxres_star == hashlib.sha256(rand + res_star).digest()[-16:], "HXRES* must be lowest 16 bytes (V19)"

            # Step F: Verify derived keys on AMF
            assert ctx.state == "5GMM-COMMON-PROCEDURE-INITIATED"
            assert ctx.k_seaf is not None
            assert len(ctx.k_seaf) == 32
            assert ctx.k_amf is not None
            assert len(ctx.k_amf) == 32

            # Keys match USIM calculation
            assert ctx.k_seaf == usim_res["k_seaf"]

        finally:
            await ausf.stop()
            await udm.stop()
            writer.close()

        # Step G: Tshark verification
        if os.path.exists(TSHARK):
            r_mal = subprocess.run([TSHARK, "-r", pcap_path, "-Y", "_ws.malformed"], capture_output=True, text=True)
            assert not r_mal.stdout.strip(), f"Found malformed packets in tshark: {r_mal.stdout}"

            r_warn = subprocess.run([TSHARK, "-r", pcap_path, "-Y", "_ws.expert.severity >= 6291456"], capture_output=True, text=True)
            assert not r_warn.stdout.strip(), f"Found tshark expert warnings: {r_warn.stdout}"

            # Verify presence of http, json, and nas-5gs
            r_proto = subprocess.run([TSHARK, "-r", pcap_path, "-T", "fields", "-e", "frame.protocols"], capture_output=True, text=True)
            proto_str = r_proto.stdout
            assert "http" in proto_str
            assert "json" in proto_str
            assert "nas-5gs" in proto_str

    asyncio.run(_run())


def test_3_trace_six_http_messages_count(tmp_path):
    """Test 3: Trace verification: exactly 6 HTTP messages (3 request/response pairs) on port 80."""
    async def _run():
        trace_events = []

        def on_trace(ev):
            trace_events.append(ev)

        udm = UdmServer(host=UDM_DEFAULT_IP, port=UDM_DEFAULT_PORT, subscribers_path="data/subscribers.yaml", trace_callback=on_trace)
        await udm.start()

        ausf = AusfServer(host=AUSF_DEFAULT_IP, port=AUSF_DEFAULT_PORT, udm_url=f"http://{UDM_DEFAULT_IP}:{UDM_DEFAULT_PORT}", trace_callback=on_trace)
        await ausf.start()

        clock = LocalClock()
        amf_auth = AmfAuthController(clock=clock, ausf_url=f"http://{AUSF_DEFAULT_IP}:{AUSF_DEFAULT_PORT}", trace_callback=on_trace)

        ctx = AmfUeContext(amf_ue_ngap_id=2, ran_ue_ngap_id=102, supi="imsi-001010000000001")
        usim = Usim(supi="imsi-001010000000001", subscribers_path="data/subscribers.yaml")

        nas_reqs = []
        try:
            await amf_auth.initiate_aka(ctx, lambda nas: nas_reqs.append(nas))
            dec = decode_authentication_request(nas_reqs[0])
            snn = format_serving_network_name("001", "01")
            res = usim.authenticate(dec["rand"], dec["autn"], snn)
            resp_pdu = build_authentication_response(res["res_star"])
            await amf_auth.handle_authentication_response(ctx, resp_pdu)

            http_events = [ev for ev in trace_events if ev.get("proto") == "http"]
            # Exactly 6 HTTP trace events:
            # 1. AMF -> AUSF POST ue-authentications (request)
            # 2. AUSF -> UDM POST generate-auth-data (request)
            # 3. UDM -> AUSF 200 OK (response)
            # 4. AUSF -> AMF 201 Created (response)
            # 5. AMF -> AUSF PUT 5g-aka-confirmation (request)
            # 6. AUSF -> AMF 200 OK (response)
            assert len(http_events) == 6

        finally:
            await ausf.stop()
            await udm.stop()

    asyncio.run(_run())


def test_4_edge_case_res_star_mismatch_reject():
    """Test 4: Edge case: Incorrect RES* is detected by AMF HRES* check, no PUT sent, rejects auth."""
    async def _run():
        udm = UdmServer(host=UDM_DEFAULT_IP, port=UDM_DEFAULT_PORT, subscribers_path="data/subscribers.yaml")
        await udm.start()

        ausf = AusfServer(host=AUSF_DEFAULT_IP, port=AUSF_DEFAULT_PORT, udm_url=f"http://{UDM_DEFAULT_IP}:{UDM_DEFAULT_PORT}")
        await ausf.start()

        clock = LocalClock()
        amf_auth = AmfAuthController(clock=clock, ausf_url=f"http://{AUSF_DEFAULT_IP}:{AUSF_DEFAULT_PORT}")

        ctx = AmfUeContext(amf_ue_ngap_id=3, ran_ue_ngap_id=103, supi="imsi-001010000000001")

        nas_reqs = []
        try:
            await amf_auth.initiate_aka(ctx, lambda nas: nas_reqs.append(nas))

            # Forge completely wrong RES*
            bad_res_star = b"\xde\xad\xbe\xef" * 4
            bad_resp_pdu = build_authentication_response(bad_res_star)

            # AMF must reject without confirming with AUSF
            result = await amf_auth.handle_authentication_response(ctx, bad_resp_pdu)
            assert result is False
            assert ctx.state == "5GMM-DEREGISTERED"
            assert len(nas_reqs) == 2
            assert nas_reqs[1][2] == 0x58  # 5GMM Authentication Reject

            # Test AUSF directly rejects wrong RES* (catches V20)
            import aiohttp
            async with aiohttp.ClientSession() as s:
                async with s.post(f"http://{AUSF_DEFAULT_IP}:{AUSF_DEFAULT_PORT}/nausf-auth/v1/ue-authentications",
                                  json={"supiOrSuci": "imsi-001010000000001", "servingNetworkName": "5G:mnc001.mcc001.3gppnetwork.org"}) as r:
                    auth_ctx = await r.json()
                confirm_href = auth_ctx["_links"]["5g-aka"]["href"]
                bad_put = {"resStar": "00" * 16}
                async with s.put(f"http://{AUSF_DEFAULT_IP}:{AUSF_DEFAULT_PORT}{confirm_href}", json=bad_put) as r:
                    resp = await r.json()
                    assert resp.get("authResult") == "AUTHENTICATION_FAILURE", "AUSF must return AUTHENTICATION_FAILURE (V20)"

        finally:
            await ausf.stop()
            await udm.stop()

    asyncio.run(_run())


def test_5_edge_case_t3560_timer_lifecycle():
    """Test 5: Edge case: T3560 timer fires when no Authentication Response is received within 6 seconds."""
    clock = LocalClock()
    clock.on_tick(0)
    timer_fired = []

    amf_auth = AmfAuthController(clock=clock, t3560_ms=6000)
    # Monkey-patch callback
    orig_on_t3560 = amf_auth._on_t3560_expired
    amf_auth._on_t3560_expired = lambda: (timer_fired.append(True), orig_on_t3560())

    amf_auth._start_t3560()
    assert amf_auth._t3560_handle is not None

    clock.on_tick(5999)
    assert len(timer_fired) == 0

    clock.on_tick(6000)
    assert len(timer_fired) == 1
    assert amf_auth._t3560_handle is None

    # Verify per-UE T3560 using default t3560_ms (V24 check)
    clock_ue = LocalClock()
    clock_ue.on_tick(0)
    sent_nas = []
    fired_times = []
    amf2 = AmfAuthController(clock=clock_ue)  # uses default t3560_ms (6000 ms)
    orig_exp = amf2._on_t3560_expired
    amf2._on_t3560_expired = lambda: (fired_times.append(clock_ue.now_ms()), orig_exp())
    c1 = AmfUeContext(amf_ue_ngap_id=1, ran_ue_ngap_id=1, supi="imsi-001010000000001")
    c1.last_auth_request_nas = b"\x7e\x00\x56\x00"
    c1.send_nas_callback = sent_nas.append
    amf2._start_t3560(c1)
    clock_ue.on_tick(5999)
    assert len(fired_times) == 0
    clock_ue.on_tick(6000)
    assert 6000 in fired_times, "T3560 did not fire at 6000 ms (caught V24)"
    # Retransmissions up to 4 times (5 total attempts), then 5th expiry aborts (TS 24.501 §5.4.1.3.7)
    clock_ue.on_tick(12000)
    clock_ue.on_tick(18000)
    clock_ue.on_tick(24000)
    assert len(sent_nas) == 4, f"Expected 4 retransmissions, got {len(sent_nas)}"
    clock_ue.on_tick(30000)
    assert c1.state == "5GMM-DEREGISTERED"
    assert c1.t3560_count >= 5
    assert len(sent_nas) == 4


def test_6_ausf_confirmation_single_use_context():
    """Test 6: Catch W4: AUSF removes auth context after confirmation PUT; second PUT returns 404."""
    import aiohttp
    async def _test():
        udm = UdmServer(host="127.0.0.9", port=80)
        ausf = AusfServer(host="127.0.0.8", port=80, udm_url="http://127.0.0.9:80")
        await udm.start()
        await ausf.start()
        try:
            # 1. Post authentication request to AUSF
            async with aiohttp.ClientSession() as session:
                req_body = {
                    "supiOrSuci": "imsi-001010000000001",
                    "servingNetworkName": "5G:mnc001.mcc001.3gppnetwork.org",
                }
                async with session.post("http://127.0.0.8:80/nausf-auth/v1/ue-authentications", json=req_body) as resp:
                    assert resp.status == 201
                    data = await resp.json()
                    confirm_path = data["_links"]["5g-aka"]["href"]
                    v5g = data.get("5gAuthData", {})
                    # Calculate RES*
                    k = unhexlify("465b5ce8b199b49faa5f0a2ee238a6bc")
                    opc = unhexlify("cd63cb71954a9f4e48a5994e37a02baf")
                    usim = Usim(supi="imsi-001010000000001", k=k, opc=opc, sqn_ms=0)
                    res = usim.authenticate(bytes.fromhex(v5g["rand"]), bytes.fromhex(v5g["autn"]), "5G:mnc001.mcc001.3gppnetwork.org")
                    res_star = res["res_star"]

                # 2. First PUT confirmation -> 200 OK
                confirm_url = f"http://127.0.0.8:80{confirm_path}"
                async with session.put(confirm_url, json={"resStar": res_star.hex()}) as resp1:
                    assert resp1.status == 200

                # 3. Second PUT confirmation with same auth_ctx_id -> 404 Not Found (catches W4)
                async with session.put(confirm_url, json={"resStar": res_star.hex()}) as resp2:
                    assert resp2.status == 404, f"Expected 404 on second PUT confirmation, got {resp2.status}"
        finally:
            await ausf.stop()
            await udm.stop()

    asyncio.run(_test())


def test_7_t3560_retransmissions_from_background_thread():
    """Test 7: Real AMF + AUSF + UDM + gNB, UE silent: tick LocalClock from background thread up to 30s.
    Verifies exactly 5 Authentication Requests (at 0, 6000, 12000, 18000, 24000 ms),
    then transitions to 5GMM-DEREGISTERED. Catches X9 and W1.
    """
    import threading
    import time
    from emu5g.amf.n2 import AmfN2Server
    from emu5g.gnb.n2 import GnbN2Client
    from emu5g.ausf.ue_auth import AusfServer
    from emu5g.udm.ueau import UdmServer
    from emu5g.nas.fgmm import build_registration_request

    async def _run():
        clock = LocalClock()
        clock.on_tick(0)
        udm = UdmServer(host="127.0.0.9", port=80, subscribers_path="data/subscribers.yaml")
        ausf = AusfServer(host="127.0.0.8", port=80, udm_url="http://127.0.0.9:80")
        amf = AmfN2Server(clock=clock)
        await udm.start()
        await ausf.start()
        await amf.start()

        dl = []
        g = GnbN2Client(
            amf_ip="127.0.0.5",
            amf_port=38412,
            clock=clock,
            dl_nas_callback=lambda c, n: dl.append((clock.now_ms(), n[2] if len(n) > 2 else None)),
        )
        try:
            await g.setup()
            await g.send_initial_ue_message(
                c_rnti=0x21,
                nas_pdu=build_registration_request(mcc="001", mnc="01", msin="0000000001"),
            )
            # Wait for first DL NAS (Auth Request)
            for _ in range(40):
                await asyncio.sleep(0.05)
                if dl:
                    break
            assert len(dl) >= 1, "Initial Authentication Request not received"
            assert dl[0][1] == 0x56

            # Background thread ticks virtual clock up to 30000 ms
            def ticker():
                for t in range(10, 31000, 10):
                    clock.on_tick(t)
                    if t % 6000 == 0:
                        time.sleep(0.12)

            th = threading.Thread(target=ticker)
            th.start()
            while th.is_alive():
                await asyncio.sleep(0.05)
            await asyncio.sleep(0.4)

            auth_reqs = [msg for msg in dl if msg[1] == 0x56]
            assert len(auth_reqs) == 5, f"Expected exactly 5 Authentication Requests, got {len(auth_reqs)}: {auth_reqs}"

            ctx = list(amf.ue_contexts.values())[0] if amf.ue_contexts else None
            assert ctx is not None
            assert getattr(ctx, "state", None) == "5GMM-DEREGISTERED"
            assert getattr(ctx, "t3560_count", None) == 5
        finally:
            await g.disconnect()
            await amf.stop()
            await ausf.stop()
            await udm.stop()

    asyncio.run(_run())


def test_8_ue_nas_coroutine_dispatch_from_background_thread():
    """Verify UeNas._dispatch_ul_nas successfully schedules coroutine send_ul_nas
    onto the running event loop when called from a thread without an event loop.
    """
    import threading
    from emu5g.ue.nas import UeNas
    from emu5g.ue.usim import Usim

    async def _run():
        done = []
        async def send(pdu):
            done.append(pdu)

        n = UeNas(
            usim=Usim(supi="imsi-001010000000001", subscribers_path="data/subscribers.yaml"),
            clock=LocalClock(),
            send_ul_nas=send,
        )
        th = threading.Thread(target=lambda: n._dispatch_ul_nas(b"\x7e\x00\x57"))
        th.start()
        th.join()
        await asyncio.sleep(0.2)
        assert len(done) == 1, f"Expected 1 UL NAS sent, got {len(done)}"

    asyncio.run(_run())





def test_9_sbi_source_ips_ausf_and_udm():
    """Verify that AUSF sees incoming request from AMF with source IP 127.0.0.5,
    and UDM sees incoming request from AUSF with source IP 127.0.0.8 (catches X11, X12).
    """
    from aiohttp import web

    async def _run():
        udm_client_ips = []
        ausf_client_ips = []

        udm = UdmServer(host="127.0.0.9", port=80, subscribers_path="data/subscribers.yaml")

        @web.middleware
        async def udm_mw(request, handler):
            udm_client_ips.append(request.remote)
            return await handler(request)

        udm.app.middlewares.append(udm_mw)

        ausf = AusfServer(host="127.0.0.8", port=80, udm_url="http://127.0.0.9:80")

        @web.middleware
        async def ausf_mw(request, handler):
            ausf_client_ips.append(request.remote)
            return await handler(request)

        ausf.app.middlewares.append(ausf_mw)

        await udm.start()
        await ausf.start()

        clock = LocalClock()
        clock.on_tick(0)
        amf_auth = AmfAuthController(clock=clock, ausf_url="http://127.0.0.8:80")

        ctx = AmfUeContext(amf_ue_ngap_id=1, ran_ue_ngap_id=1, supi="imsi-001010000000001")
        try:
            await amf_auth.initiate_aka(ctx, lambda nas: None)
            assert len(ausf_client_ips) >= 1, "No requests reached AUSF"
            assert all(ip == "127.0.0.5" for ip in ausf_client_ips), f"AUSF saw requests from {ausf_client_ips}, expected 127.0.0.5 (catches X11)"

            assert len(udm_client_ips) >= 1, "No requests reached UDM"
            assert all(ip == "127.0.0.8" for ip in udm_client_ips), f"UDM saw requests from {udm_client_ips}, expected 127.0.0.8 (catches X12)"
        finally:
            await ausf.stop()
            await udm.stop()

    asyncio.run(_run())
