"""Tests for Task T2.2c: SUCI Calculation and De-concealment using ECIES Profile A.

References:
- 3GPP TS 33.501 Annex C.3 (ECIES Procedures), C.3.4.1 (Profile A), C.4 (Test Data).
- 3GPP TS 24.501 §9.11.3.4 (5GS Mobile Identity SUCI).
- 3GPP TS 29.503 §5.2.2.2 (Nudm_UEAU generate-auth-data).

Test Scope:
1. Unit: Conformance test against TS 33.501 Annex C.4.3.1 vector + 100 random SUCI generations.
2. Defensive: 1-bit tampering in ciphertext, MAC tag, or eph_pub rejected without decrypting; HTTP 400 ProblemDetails.
3. Integration: End-to-end 5G-AKA flow with Profile A SUCI + tshark verification (nas-5gs.mm.suci.scheme_id == 1).
"""

import asyncio
from binascii import hexlify, unhexlify
import json
import os
from pathlib import Path
import subprocess

import pytest
import aiohttp
from pycrate_mobile import TS24501_IE as IE, TS24501_FGMM as FGMM

from emu5g.amf.auth import AmfAuthController, format_serving_network_name
from emu5g.amf.ue_ctx import AmfUeContext
from emu5g.ausf.ue_auth import AusfServer
from emu5g.collector.pcapng import PcapNGWriter
from emu5g.common.simclock import LocalClock
from emu5g.common.trace import make_trace_event
from emu5g.nas.fgmm import (
    build_authentication_request,
    build_authentication_response,
    build_registration_request,
    decode_authentication_request,
    decode_registration_request,
)
from emu5g.nas.suci import (
    ansi_x963_kdf,
    bcd_to_msin,
    build_suci_profile_a,
    encrypt_suci_profile_a,
    msin_to_bcd,
    parse_suci,
    suci_to_nai,
)
from emu5g.ngap.codec import encode_initial_ue_message
from emu5g.udm.sidf import SubscriptionIdentifierDeconcealingFunction
from emu5g.udm.ueau import UdmServer
from emu5g.ue.usim import Usim

TSHARK = os.environ.get("TSHARK", r"D:\Tools\Wireshark\tshark.exe")
VECTOR_FILE = Path("tests/data/suci_profile_a.json")


def test_1_conformance_annex_c4_vector_and_random_100():
    """Test 1: TS 33.501 Annex C.4.3.1 vector conformance and 100 random distinct SUCIs."""
    assert VECTOR_FILE.exists(), f"Missing normative vector file: {VECTOR_FILE}"
    with open(VECTOR_FILE, "r", encoding="utf-8") as f:
        vec = json.load(f)

    # 1. Plaintext BCD of MSIN
    msin = vec["msin"]
    bcd = msin_to_bcd(msin)
    assert bcd.hex() == vec["scheme_input_bcd_hex"], "MSIN BCD encoding mismatch"
    assert bcd_to_msin(bcd) == msin, "MSIN BCD decoding mismatch"

    # 2. Encryption using test vector keys
    hn_pub_bytes = unhexlify(vec["home_network_public_key_hex"])
    eph_priv_bytes = unhexlify(vec["ephemeral_private_key_hex"])

    scheme_output, eph_pub_bytes = encrypt_suci_profile_a(
        msin=msin,
        hn_pub_bytes=hn_pub_bytes,
        ephemeral_priv_override=eph_priv_bytes,
    )

    assert eph_pub_bytes.hex() == vec["ephemeral_public_key_hex"], "Ephemeral public key mismatch"
    ciphertext = scheme_output[32:-8]
    mac_tag = scheme_output[-8:]
    assert ciphertext.hex() == vec["ciphertext_hex"], "Ciphertext mismatch with C.4.3.1"
    assert mac_tag.hex() == vec["mac_tag_hex"], "MAC tag mismatch with C.4.3.1"
    assert scheme_output.hex() == vec["scheme_output_hex"], "Scheme output mismatch with C.4.3.1"

    # 3. UDM SIDF de-concealment of normative test vector
    sidf = SubscriptionIdentifierDeconcealingFunction()
    sidf.add_key(
        key_id=1,
        priv_bytes=unhexlify(vec["home_network_private_key_hex"]),
        scheme=1,
        pub_bytes=hn_pub_bytes,
    )

    supi = sidf.deconceal(
        scheme_output=scheme_output,
        hnpk_id=1,
        mcc=vec["mcc"],
        mnc=vec["mnc"],
        scheme_id=1,
    )
    expected_supi = f"imsi-{vec['mcc']}{vec['mnc']}{vec['msin']}"
    assert supi == expected_supi, f"Deconcealed SUPI {supi} != expected {expected_supi}"

    # 4. 100 random SUCI generations for imsi-001010000000001
    test_msin = "0000000001"
    test_mcc = "001"
    test_mnc = "01"
    test_supi = f"imsi-{test_mcc}{test_mnc}{test_msin}"

    generated_outputs = set()
    for _ in range(100):
        out, pub = encrypt_suci_profile_a(msin=test_msin, hn_pub_bytes=hn_pub_bytes)
        assert out not in generated_outputs, "Ephemeral key was reused: collision detected!"
        generated_outputs.add(out)

        # SIDF must de-conceal all 100 correctly
        dec_supi = sidf.deconceal(scheme_output=out, hnpk_id=1, mcc=test_mcc, mnc=test_mnc, scheme_id=1)
        assert dec_supi == test_supi

    assert len(generated_outputs) == 100, "Expected 100 distinct scheme outputs"


def test_2_tamper_rejection_and_error_handling():
    """Test 2: Rejection of 1-bit tampered ciphertext/MAC without decrypting and HTTP 400 ProblemDetails."""
    with open(VECTOR_FILE, "r", encoding="utf-8") as f:
        vec = json.load(f)

    sidf = SubscriptionIdentifierDeconcealingFunction()
    sidf.add_key(
        key_id=1,
        priv_bytes=unhexlify(vec["home_network_private_key_hex"]),
        scheme=1,
    )
    valid_output = unhexlify(vec["scheme_output_hex"])

    # 1. Flip 1 bit in ciphertext (bytes 32..36)
    tampered_cipher = bytearray(valid_output)
    tampered_cipher[33] ^= 0x01
    with pytest.raises(ValueError, match="MAC verification failed"):
        sidf.deconceal(bytes(tampered_cipher), hnpk_id=1, mcc="274", mnc="012", scheme_id=1)

    # 2. Flip 1 bit in MAC tag (last 8 bytes)
    tampered_mac = bytearray(valid_output)
    tampered_mac[-1] ^= 0x01
    with pytest.raises(ValueError, match="MAC verification failed"):
        sidf.deconceal(bytes(tampered_mac), hnpk_id=1, mcc="274", mnc="012", scheme_id=1)

    # 3. Flip 1 bit in ephemeral public key (first 32 bytes)
    tampered_eph = bytearray(valid_output)
    tampered_eph[5] ^= 0x01
    with pytest.raises(ValueError, match="MAC verification failed"):
        sidf.deconceal(bytes(tampered_eph), hnpk_id=1, mcc="274", mnc="012", scheme_id=1)

    # 4. Unknown key ID
    with pytest.raises(ValueError, match="Unknown Home Network Public Key Identifier"):
        sidf.deconceal(valid_output, hnpk_id=99, mcc="274", mnc="012", scheme_id=1)

    # 5. Output too short
    with pytest.raises(ValueError, match="scheme output too short"):
        sidf.deconceal(valid_output[:35], hnpk_id=1, mcc="274", mnc="012", scheme_id=1)

    # 6. SBI UDM integration: HTTP 400 ProblemDetails returned on invalid SUCI
    async def _test_udm_sbi():
        udm = UdmServer(host="127.0.0.9", port=80, subscribers_path="data/subscribers.yaml")
        await udm.start()
        try:
            async with aiohttp.ClientSession() as session:
                # Format a tampered NAI SUCI
                tampered_hex = bytes(tampered_mac).hex()
                tampered_suci = f"suci-0-274-012-0000-1-1-{tampered_hex}"
                url = f"http://127.0.0.9:80/nudm-ueau/v1/{tampered_suci}/security-information/generate-auth-data"
                payload = {"servingNetworkName": "5G:mnc012.mcc274.3gppnetwork.org"}

                async with session.post(url, json=payload) as resp:
                    assert resp.status == 400, f"Expected HTTP 400, got {resp.status}"
                    prob = await resp.json()
                    assert prob["status"] == 400
                    assert prob["cause"] == "SUCI_DECONCEAL_ERROR"
                    assert "MAC verification failed" in prob["detail"]
        finally:
            await udm.stop()

    asyncio.run(_test_udm_sbi())


def test_3_integration_profile_a_aka_flow_and_tshark(tmp_path):
    """Test 3: End-to-end 5G-AKA flow with Profile A SUCI + tshark dissection (nas-5gs.mm.suci.scheme_id == 1)."""
    async def _run():
        clock = LocalClock()
        trace_events = []

        def trace_cb(ev):
            trace_events.append(ev)

        # 1. Start UDM and AUSF SBI servers
        udm = UdmServer(host="127.0.0.9", port=80, subscribers_path="data/subscribers.yaml", trace_callback=trace_cb)
        ausf = AusfServer(host="127.0.0.8", port=80, udm_url="http://127.0.0.9:80", trace_callback=trace_cb)
        await udm.start()
        await ausf.start()

        try:
            # 2. UE builds Registration Request using Profile A SUCI
            mcc = "001"
            mnc = "01"
            msin = "0000000001"
            supi = f"imsi-{mcc}{mnc}{msin}"

            nas_pdu = build_registration_request(
                mcc=mcc,
                mnc=mnc,
                msin=msin,
                suci_protection="profileA",
                hnpk_id=1,
            )

            # Check pycrate decode
            parsed_reg = decode_registration_request(nas_pdu)
            assert parsed_reg["ngksi"] == 7
            suci_data = parsed_reg["suci"]
            assert suci_data["scheme_id"] == 1, "Expected scheme_id == 1 in parsed Registration Request"
            assert suci_data["hnpkid"] == 1

            # Format NAI SUCI string for SBI
            nai_suci = suci_to_nai(suci_data)
            assert nai_suci.startswith("suci-0-001-01-0000-1-1-")

            # 3. Simulate NGAP InitialUEMessage export to PCAPNG
            ngap_pdu = encode_initial_ue_message(
                ran_ue_ngap_id=1,
                nas_pdu=nas_pdu,
                cell_identity=1,
                tac=b"\x00\x00\x01",
                mcc=mcc,
                mnc=mnc,
                establishment_cause="mo-Signalling",
            )
            pcap_path = str(tmp_path / "profile_a_suci.pcapng")
            writer = PcapNGWriter(pcap_path)
            ev = make_trace_event(
                run_id="test_t2_2c",
                ts_sim_ms=0,
                src="gNB",
                dst="AMF",
                iface="N2",
                proto="ngap",
                name="InitialUEMessage",
                kind="msg",
                raw_hex=ngap_pdu.hex(),
                plain_hex=ngap_pdu.hex(),
                l4={"proto": "sctp", "src": "127.0.0.2:38412", "dst": "127.0.0.5:38412", "ppid": 60},
            )
            writer.write_event(ev)
            writer.close()

            # 4. Tshark dissection verification
            if os.path.exists(TSHARK):
                flags = ["-d", "sctp.port==38412,ngap"]
                # Condition: nas-5gs.mm.suci.scheme_id == 1
                r_sch = subprocess.run([TSHARK, *flags, "-r", pcap_path, "-Y", "nas-5gs.mm.suci.scheme_id == 1"], capture_output=True, text=True)
                assert r_sch.stdout.strip(), "tshark failed to find nas-5gs.mm.suci.scheme_id == 1"

                # Condition: 0 malformed
                r_mal = subprocess.run([TSHARK, *flags, "-r", pcap_path, "-Y", "_ws.malformed"], capture_output=True, text=True)
                assert not r_mal.stdout.strip(), f"tshark found malformed packets: {r_mal.stdout}"

            # 5. AMF initiates 5G-AKA via AUSF using Profile A SUCI
            snn = format_serving_network_name(mcc, mnc)
            ctx = AmfUeContext(amf_ue_ngap_id=1, ran_ue_ngap_id=1, suci=suci_data)
            amf_auth = AmfAuthController(
                clock=clock,
                ausf_url="http://127.0.0.8:80",
                trace_callback=trace_cb,
            )

            nas_requests = []
            init_ok = await amf_auth.initiate_aka(
                ctx=ctx,
                send_nas_callback=lambda nas: nas_requests.append(nas),
                mcc=mcc,
                mnc=mnc,
                suci_or_supi_override=nai_suci,
            )
            assert init_ok is True
            assert len(nas_requests) == 1
            dec_auth_req = decode_authentication_request(nas_requests[0])

            # 6. UE USIM verifies AUTN and calculates RES*
            usim = Usim(
                supi=supi,
                subscribers_path="data/subscribers.yaml",
            )
            ue_res = usim.authenticate(dec_auth_req["rand"], dec_auth_req["autn"], serving_network_name=snn)
            assert ue_res["status"] == "SUCCESS"
            res_star = ue_res["res_star"]
            resp_pdu = build_authentication_response(res_star)

            # 7. AMF completes authentication with AUSF
            aka_complete = await amf_auth.handle_authentication_response(ctx, resp_pdu)
            assert aka_complete is True
            assert ctx.state == "5GMM-REGISTERED"
            assert ctx.k_seaf is not None
            assert ctx.supi == supi, f"Final SUPI {ctx.supi} != expected {supi}"

        finally:
            await ausf.stop()
            await udm.stop()

    asyncio.run(_run())
