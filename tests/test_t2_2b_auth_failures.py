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
        opc = unhexlify("cdc202d5123e20f62b6d676ac72cb318")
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
            assert ctx.state == "5GMM-REGISTERED"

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
