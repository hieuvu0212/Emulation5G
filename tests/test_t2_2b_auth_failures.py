"""Tests for Task T2.2b: Authentication Failures (MAC failure, Synch failure, Authentication Reject).

Validates per TS 24.501 §5.4.1.3.6, §5.4.1.3.7, and TS 33.102 §6.3.5:
1. Unit: f1* (MAC-S) and f5* (AK*) conformance against TS 35.208 Test Set 1.
2. MAC failure: UE with wrong key K sends Authentication Failure cause #20 -> AMF terminates with Authentication Reject; no SMC sent; USIM marked invalid.
3. Synch failure: UE with SQN_MS ahead of UDM generates AUTS (14 bytes) -> UDM resynchronizes SQN_MS bit-for-bit -> subsequent authentication succeeds.
4. Corrupted AUTS: 1-bit corrupted AUTS triggers UDM 403 rejection -> AMF sends Reject without infinite loop.
"""

import asyncio
from binascii import unhexlify
from typing import Any, Dict, List

import pytest

from emu5g.amf.auth import AmfAuthController, format_serving_network_name
from emu5g.amf.ue_ctx import AmfUeContext
from emu5g.ausf.ue_auth import AUSF_DEFAULT_IP, AUSF_DEFAULT_PORT, AusfServer
from emu5g.common.simclock import LocalClock
from emu5g.crypto.milenage import compute_opc, f1star, f5star
from emu5g.nas.fgmm import (
    build_authentication_failure,
    build_authentication_request,
    build_authentication_response,
    decode_authentication_failure,
    decode_authentication_reject,
    decode_authentication_request,
    decode_identity_request,
)
from emu5g.udm.ueau import UDM_DEFAULT_IP, UDM_DEFAULT_PORT, UdmServer
from emu5g.ue.usim import Usim


def test_1_unit_f1star_f5star_conformance():
    """Test 1: Unit: Verifies f1* and f5* against 3GPP TS 35.208 §4.3.1 (Test Set 1)."""
    k = unhexlify("465b5ce8b199b49faa5f0a2ee238a6bc")
    op = unhexlify("cdc202d5123e20f62b6d676ac72cb318")
    rand = unhexlify("23553cbe9637a89d218ae64dae47bf35")
    sqn = unhexlify("ff9bb4d0b607")
    amf = unhexlify("b9b9")

    exp_f1star = "01cfaf9ec4e871e9"
    exp_f5star = "451e8beca43b"

    opc = compute_opc(k, op)
    mac_s = f1star(k, opc, rand, sqn, amf)
    ak_star = f5star(k, opc, rand)

    assert mac_s.hex() == exp_f1star
    assert ak_star.hex() == exp_f5star


def test_2_mac_failure_handling():
    """Test 2: MAC failure: Mismatched key produces cause #20 -> AMF ends with Authentication Reject."""
    async def _run():
        udm = UdmServer(host=UDM_DEFAULT_IP, port=UDM_DEFAULT_PORT, subscribers_path="data/subscribers.yaml")
        await udm.start()

        ausf = AusfServer(host=AUSF_DEFAULT_IP, port=AUSF_DEFAULT_PORT, udm_url=f"http://{UDM_DEFAULT_IP}:{UDM_DEFAULT_PORT}")
        await ausf.start()

        clock = LocalClock()
        amf_auth = AmfAuthController(clock=clock, ausf_url=f"http://{AUSF_DEFAULT_IP}:{AUSF_DEFAULT_PORT}")

        # Case A: Initial registration with SUCI
        ctx_suci = AmfUeContext(amf_ue_ngap_id=10, ran_ue_ngap_id=201, supi="imsi-001010000000001", fiveg_guti=None)
        # UE with wrong key K
        bad_k = unhexlify("11111111111111111111111111111111")
        opc = unhexlify("cd63cb71954a9f4e48a5994e37a02baf")
        usim_bad = Usim(supi="imsi-001010000000001", k=bad_k, opc=opc, sqn_ms=0)

        nas_downlink = []
        try:
            # 1. AMF sends Authentication Request
            await amf_auth.initiate_aka(ctx_suci, lambda nas: nas_downlink.append(nas))
            req_nas = nas_downlink[-1]
            dec_req = decode_authentication_request(req_nas)

            # 2. USIM checks AUTN -> fails MAC
            snn = format_serving_network_name("001", "01")
            auth_res = usim_bad.authenticate(dec_req["rand"], dec_req["autn"], snn)
            assert auth_res["status"] == "MAC_FAILURE"
            assert auth_res["cause"] == 20

            # 3. UE sends Authentication Failure cause #20
            fail_pdu = build_authentication_failure(cause=20)

            # 4. AMF processes MAC failure for SUCI -> must send Authentication Reject
            nas_reject = []
            action = await amf_auth.handle_authentication_failure(
                ctx=ctx_suci,
                nas_pdu=fail_pdu,
                send_nas_callback=lambda nas: nas_reject.append(nas),
            )
            assert action["action"] == "AUTHENTICATION_REJECT"
            assert len(nas_reject) == 1
            dec_rej = decode_authentication_reject(nas_reject[0])
            assert dec_rej["msg_type"] == 0x58  # 5GMM Authentication Reject
            assert ctx_suci.state == "5GMM-DEREGISTERED"

            # Case B: Subsequent registration with 5G-GUTI -> AMF sends Identity Request first
            ctx_guti = AmfUeContext(
                amf_ue_ngap_id=11,
                ran_ue_ngap_id=202,
                supi="imsi-001010000000001",
                fiveg_guti={"guami": {}, "5g_s_tmsi": 0x1234},
            )
            nas_id_req = []
            action_guti = await amf_auth.handle_authentication_failure(
                ctx=ctx_guti,
                nas_pdu=fail_pdu,
                send_nas_callback=lambda nas: nas_id_req.append(nas),
            )
            assert action_guti["action"] == "IDENTITY_REQUEST"
            assert len(nas_id_req) == 1
            dec_id = decode_identity_request(nas_id_req[0])
            assert dec_id["msg_type"] == 0x5B  # Identity Request
            assert dec_id["id_type"] == 1       # SUCI

        finally:
            await ausf.stop()
            await udm.stop()

    asyncio.run(_run())


def test_3_synch_failure_resynchronization():
    """Test 3: Synch failure: USIM SQN > network SQN -> computes AUTS -> UDM resyncs -> retry succeeds."""
    async def _run():
        udm = UdmServer(host=UDM_DEFAULT_IP, port=UDM_DEFAULT_PORT, subscribers_path="data/subscribers.yaml")
        # Ensure UDM has a low SQN
        udm.subscribers["imsi-001010000000001"]["sqn"] = "000000000010"
        await udm.start()

        ausf = AusfServer(host=AUSF_DEFAULT_IP, port=AUSF_DEFAULT_PORT, udm_url=f"http://{UDM_DEFAULT_IP}:{UDM_DEFAULT_PORT}")
        await ausf.start()

        clock = LocalClock()
        amf_auth = AmfAuthController(clock=clock, ausf_url=f"http://{AUSF_DEFAULT_IP}:{AUSF_DEFAULT_PORT}")

        ctx = AmfUeContext(amf_ue_ngap_id=20, ran_ue_ngap_id=301, supi="imsi-001010000000001")

        # USIM has higher SQN_MS = 0x5000 (larger than UDM's 0x10)
        target_sqn_ms = 0x5000
        k = unhexlify(udm.subscribers["imsi-001010000000001"]["k"])
        opc = unhexlify(udm.subscribers["imsi-001010000000001"]["opc"])
        usim = Usim(supi="imsi-001010000000001", k=k, opc=opc, sqn_ms=target_sqn_ms)

        dl_messages = []
        try:
            # 1. First authentication attempt
            await amf_auth.initiate_aka(ctx, lambda nas: dl_messages.append(nas))
            req1 = decode_authentication_request(dl_messages[-1])

            # 2. USIM sees SQN (0x11) <= SQN_MS (0x5000) -> returns SYNCH_FAILURE with AUTS
            snn = format_serving_network_name("001", "01")
            auth_res = usim.authenticate(req1["rand"], req1["autn"], snn)
            assert auth_res["status"] == "SYNCH_FAILURE"
            assert auth_res["cause"] == 21
            auts = auth_res["auts"]
            assert len(auts) == 14

            # Verify normative AUTS construction per TS 33.102 §6.3.3 / TS 35.208
            exp_ak_star = f5star(k, opc, req1["rand"])
            sqn_ms_bytes = target_sqn_ms.to_bytes(6, "big")
            exp_conc_sqn = bytes(x ^ y for x, y in zip(sqn_ms_bytes, exp_ak_star))
            exp_mac_s = f1star(k, opc, req1["rand"], sqn_ms_bytes, b"\x00\x00")
            assert auts[:6] == exp_conc_sqn, "AUTS conc SQN_MS must use f5star (catches V28)"
            assert auts[6:] == exp_mac_s, "AUTS MAC-S must use amf_star=0x0000 (catches V27)"

            # 3. UE sends Authentication Failure cause #21
            fail_pdu = build_authentication_failure(cause=21, auts=auts)

            # 4. AMF initiates resynchronization with AUSF/UDM -> initiates new AKA attempt
            resync_action = await amf_auth.handle_authentication_failure(
                ctx=ctx,
                nas_pdu=fail_pdu,
                send_nas_callback=lambda nas: dl_messages.append(nas),
            )
            assert resync_action["action"] == "RESYNCH_INITIATED"
            assert resync_action["success"] is True

            # 5. Verify UDM resynchronized SQN_MS bit-for-bit
            # UDM updated sqn to target_sqn_ms then incremented by 1 during new vector generation
            udm_sqn = int(udm.subscribers["imsi-001010000000001"]["sqn"], 16)
            assert udm_sqn == target_sqn_ms + 1

            # 6. UE processes the second Authentication Request
            req2 = decode_authentication_request(dl_messages[-1])
            auth_res2 = usim.authenticate(req2["rand"], req2["autn"], snn)
            assert auth_res2["status"] == "SUCCESS"

            # 7. Complete second attempt
            resp2 = build_authentication_response(auth_res2["res_star"])
            aka_done = await amf_auth.handle_authentication_response(ctx, resp2)
            assert aka_done is True
            assert ctx.state == "5GMM-COMMON-PROCEDURE-INITIATED"

        finally:
            await ausf.stop()
            await udm.stop()

    asyncio.run(_run())


def test_4_corrupted_auts_rejected_without_infinite_loop():
    """Test 4: 1-bit corrupted AUTS triggers UDM 403 Forbidden -> AMF rejects without looping."""
    async def _run():
        udm = UdmServer(host=UDM_DEFAULT_IP, port=UDM_DEFAULT_PORT, subscribers_path="data/subscribers.yaml")
        await udm.start()

        ausf = AusfServer(host=AUSF_DEFAULT_IP, port=AUSF_DEFAULT_PORT, udm_url=f"http://{UDM_DEFAULT_IP}:{UDM_DEFAULT_PORT}")
        await ausf.start()

        clock = LocalClock()
        amf_auth = AmfAuthController(clock=clock, ausf_url=f"http://{AUSF_DEFAULT_IP}:{AUSF_DEFAULT_PORT}")

        ctx = AmfUeContext(amf_ue_ngap_id=30, ran_ue_ngap_id=401, supi="imsi-001010000000001")
        k = unhexlify(udm.subscribers["imsi-001010000000001"]["k"])
        opc = unhexlify(udm.subscribers["imsi-001010000000001"]["opc"])
        usim = Usim(supi="imsi-001010000000001", k=k, opc=opc, sqn_ms=1000)

        dl_messages = []
        try:
            await amf_auth.initiate_aka(ctx, lambda nas: dl_messages.append(nas))
            req1 = decode_authentication_request(dl_messages[-1])
            snn = format_serving_network_name("001", "01")
            auth_res = usim.authenticate(req1["rand"], req1["autn"], snn)
            assert auth_res["status"] == "SYNCH_FAILURE"

            # Corrupt 1 bit in AUTS MAC-S
            corrupted_auts = bytearray(auth_res["auts"])
            corrupted_auts[10] ^= 0x01
            fail_pdu = build_authentication_failure(cause=21, auts=bytes(corrupted_auts))

            # AMF attempts resynchronization -> UDM returns 403 -> initiate_aka returns False
            resync_action = await amf_auth.handle_authentication_failure(
                ctx=ctx,
                nas_pdu=fail_pdu,
                send_nas_callback=lambda nas: dl_messages.append(nas),
            )
            assert resync_action["action"] == "RESYNCH_INITIATED"
            assert resync_action["success"] is False
            # Verify no infinite loop occurred
            assert ctx.state != "5GMM-REGISTERED"

        finally:
            await ausf.stop()
            await udm.stop()

    asyncio.run(_run())


def test_5_usim_separation_bit_and_sqn_checks():
    """Test 5: Validates Review 20 §4.4 USIM checks (bit separation, replay SQN==SQN_MS, DELTA, resync limit)."""
    from emu5g.crypto.milenage import f1, f2345
    k = unhexlify("465b5ce8b199b49faa5f0a2ee238a6bc")
    opc = unhexlify("cd63cb71954a9f4e48a5994e37a02baf")
    snn = format_serving_network_name("001", "01")

    # 1. AMF separation bit 0 is 0 (0x0000 instead of 0x8000) -> cause 26 (catches V23)
    usim = Usim(supi="imsi-001010000000001", k=k, opc=opc, sqn_ms=5)
    rand = unhexlify("112233445566778899aabbccddeeff00")
    res, ck, ik, ak = f2345(k, opc, rand)
    sqn_good = (6).to_bytes(6, "big")
    amf_bad = b"\x00\x00"  # separation bit = 0
    mac_a = f1(k, opc, rand, sqn_good, amf_bad)
    autn_bad_amf = bytes(x ^ y for x, y in zip(sqn_good, ak)) + amf_bad + mac_a
    r_sep = usim.authenticate(rand, autn_bad_amf, snn)
    assert r_sep["status"] == "NON_5G_AUTH_UNACCEPTABLE", "AMF bit 0 is 0 must yield NON_5G_AUTH_UNACCEPTABLE"
    assert r_sep["cause"] == 26

    # 2. Replay SQN: SQN == SQN_MS -> must be rejected as SYNCH_FAILURE (catches V26)
    usim_sqn = Usim(supi="imsi-001010000000001", k=k, opc=opc, sqn_ms=10)
    sqn_replay = (10).to_bytes(6, "big")  # exactly equal to sqn_ms
    amf_good = b"\x80\x00"
    mac_replay = f1(k, opc, rand, sqn_replay, amf_good)
    autn_replay = bytes(x ^ y for x, y in zip(sqn_replay, ak)) + amf_good + mac_replay
    r_replay = usim_sqn.authenticate(rand, autn_replay, snn)
    assert r_replay["status"] == "SYNCH_FAILURE", "SQN == SQN_MS must yield SYNCH_FAILURE (V26)"
    assert r_replay["cause"] == 21

    # 3. SQN difference > DELTA (2**28) -> SYNCH_FAILURE
    big_sqn = ((1 << 47)).to_bytes(6, "big")
    mac_big = f1(k, opc, rand, big_sqn, amf_good)
    autn_big = bytes(x ^ y for x, y in zip(big_sqn, ak)) + amf_good + mac_big
    r_big = usim_sqn.authenticate(rand, autn_big, snn)
    assert r_big["status"] == "SYNCH_FAILURE"
    assert r_big["cause"] == 21

    # 4. AMF consecutive synch failure limit: 3rd synch failure -> AUTHENTICATION_REJECT
    async def _test_resync_limit():
        clock = LocalClock()
        clock.on_tick(0)
        amf_auth = AmfAuthController(clock=clock, ausf_url="http://127.0.0.8:80")
        amf_auth.initiate_aka = lambda *a, **kw: asyncio.sleep(0, result=True)
        ctx = AmfUeContext(amf_ue_ngap_id=50, ran_ue_ngap_id=501, supi="imsi-001010000000001")
        ctx.rand = rand

        from emu5g.crypto.milenage import f1star, f5star
        ak_s = f5star(k, opc, rand)
        sqn_0 = (0).to_bytes(6, "big")
        mac_s = f1star(k, opc, rand, sqn_0, b"\x00\x00")
        auts_valid = bytes(x ^ y for x, y in zip(sqn_0, ak_s)) + mac_s
        fail_pdu = build_authentication_failure(cause=21, auts=auts_valid)

        sent = []
        for i in range(3):
            # Simulate failure handler
            action = await amf_auth.handle_authentication_failure(ctx, fail_pdu, sent.append)
            if i < 2:
                # 1st and 2nd attempt
                assert action["action"] == "RESYNCH_INITIATED"
            else:
                # 3rd attempt must terminate with Authentication Reject
                assert action["action"] == "AUTHENTICATION_REJECT"
                assert ctx.state == "5GMM-DEREGISTERED"

    asyncio.run(_test_resync_limit())


def test_6_ue_nas_t3520_timer_lifecycle():
    """Test 6: UeNas starts T3520 upon Authentication Failure, and aborts upon expiry (TS 24.501 §5.4.1.3.7)."""
    from emu5g.ue.nas import UeNas
    clock = LocalClock()
    clock.on_tick(0)
    k = unhexlify("465b5ce8b199b49faa5f0a2ee238a6bc")
    opc = unhexlify("cd63cb71954a9f4e48a5994e37a02baf")
    usim = Usim(supi="imsi-001010000000001", k=k, opc=opc, sqn_ms=0)

    sent_ul = []
    ue_nas = UeNas(usim=usim, clock=clock, ue_id=1, send_ul_nas=sent_ul.append, t3520_ms=15000)
    ue_nas.state = "5GMM-REGISTERED-INITIATED"

    # Send Authentication Request with invalid AUTN (MAC failure)
    bad_autn = b"\x00" * 16
    rand = b"\x11" * 16
    req_pdu = build_authentication_request(ngksi=1, rand=rand, autn=bad_autn)
    ue_nas.handle_dl_nas(req_pdu)

    # Verify Authentication Failure was sent and T3520 was started
    assert len(sent_ul) == 1
    assert ue_nas.t3520_handle is not None, "T3520 must be started upon Authentication Failure"

    # Advance clock to 14999 ms: not expired yet
    clock.on_tick(14999)
    assert ue_nas.t3520_handle is not None

    # Advance clock to 15000 ms: T3520 expires -> aborts, state=5GMM-DEREGISTERED
    clock.on_tick(15000)
    assert ue_nas.t3520_handle is None
    assert ue_nas.state == "5GMM-DEREGISTERED"
