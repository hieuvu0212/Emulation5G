"""Tests for Task T2.3 — NAS Security Mode Command / Complete / Reject (TS 24.501 §5.4.2, TS 33.501 §6.7.2).

Covers:
1. Unit KDF & Independent CMAC/AES-CTR:
   - K_AMF (Annex A.7), K_NASenc (Annex A.8, P0=0x01), K_NASint (Annex A.8, P0=0x02).
   - 128-NIA2 MAC and 128-NEA2 ciphering verified against an independent cryptography CMAC/AES-CTR
     implementation per TS 33.501 §D.3.1 across 3 NAS messages (SMC, SMC Complete, subsequent UL NAS).
2. End-to-End Integration & Wireshark/tshark Dissection:
   - Real UDM + AUSF + AMF + gNB + AirProcess + UE: 5G-AKA -> NAS SMC (0x5D, header type 3) ->
     NAS SMC Complete (0x5E, header type 4, IMEISV + NAS message container).
   - tshark dissects nas-5gs.mm.message_type == 0x5d, header type 4 on SMC Complete, 0 malformed, 0 warnings.
   - No secret key material logged at INFO level.
3. Negative & Security Boundary Cases:
   - Flip 1 bit in SMC -> UE sends Security Mode Reject (0x5F) with cause #24 (unprotected when no old ctx).
   - Mismatched replayed UE security capabilities -> UE sends Security Mode Reject (0x5F) with cause #23.
   - Forbidden 5G-IA0 / disallowed 5G-EA0 / plain SMC -> Reject #24.
   - Reject when an old 5G NAS security context is active -> protected with old security context (header type 2).
4. NAS COUNT, SQN Overflow (255 -> 0), Anti-Replay, and T3560 Retransmission:
   - Independent UL and DL 24-bit NAS COUNTs increment strictly.
   - SQN wraparound 255 -> 0 increments 16-bit overflow counter on both sender and receiver.
   - Replayed NAS messages (immediate and earlier SQN) and MAC-corrupted messages are discarded before decryption.
   - T3560 retransmits SMC every 6 s virtual time up to 4 times and aborts on the 5th expiry.
"""

import asyncio
from binascii import unhexlify
import hashlib
import hmac
import logging
import os
import socket
import struct
import subprocess
import pytest
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.cmac import CMAC

from emu5g.amf.auth import AmfAuthController, format_serving_network_name
from emu5g.amf.n2 import AMF_DEFAULT_IP, AMF_DEFAULT_PORT, AmfN2Server
from emu5g.amf.ue_ctx import AmfUeContext
from emu5g.ausf.ue_auth import AUSF_DEFAULT_IP, AUSF_DEFAULT_PORT, AusfServer
from emu5g.collector.pcapng import PcapNGWriter
from emu5g.common.simclock import LocalClock
from emu5g.gnb.n2 import GnbN2Client
from emu5g.gnb.rrc_conn import GnbRrcConnController
from emu5g.nas.fgmm import (
    build_authentication_reject,
    build_authentication_request,
    build_authentication_response,
    build_identity_request,
    build_registration_request,
    build_security_mode_command,
    build_security_mode_complete,
    build_security_mode_reject,
    decode_authentication_request,
    decode_security_mode_command,
    decode_security_mode_complete,
    decode_security_mode_reject,
)
from emu5g.nas.security import (
    NAS_ALG_128_NEA2,
    NAS_ALG_128_NIA2,
    NAS_ALG_NEA0,
    NAS_ALG_NIA0,
    NAS_BEARER_3GPP,
    NAS_DIR_DOWNLINK,
    NAS_DIR_UPLINK,
    NasSecurityContext,
    NasSecurityError,
    derive_nas_keys,
    SEC_HDR_INTEGRITY_CIPHERED,
    SEC_HDR_INTEGRITY_CIPHERED_NEW_CTX,
    SEC_HDR_INTEGRITY_NEW_CTX,
    is_plain_nas_allowed,
)
from emu5g.radio.air import AirClient, AirProcess
from emu5g.udm.ueau import UDM_DEFAULT_IP, UDM_DEFAULT_PORT, UdmServer
from emu5g.ue.nas import UeNas
from emu5g.ue.rrc_conn import STATE_RRC_CONNECTED, UeRrcConnController
from emu5g.ue.usim import Usim

TSHARK = r"D:\Tools\Wireshark\tshark.exe"


# ---------------------------------------------------------------------------
# Independent Reference Implementations (3GPP TS 33.501 Annex A.7, A.8, D.3.1)
# ---------------------------------------------------------------------------
def _indep_kdf(key: bytes, fc: int, *params: bytes) -> bytes:
    """Independent 3GPP TS 33.220 Annex B.2 KDF using HMAC-SHA-256."""
    s = bytes([fc])
    for p in params:
        s += p + struct.pack(">H", len(p))
    return hmac.new(key, s, hashlib.sha256).digest()


def _indep_cmac_nia2(key: bytes, count: int, bearer: int, direction: int, message: bytes) -> bytes:
    """Independent 128-NIA2 (AES-CMAC) per 3GPP TS 33.501 §D.3.1."""
    m_hdr = struct.pack(">I", count & 0xFFFFFFFF) + bytes(
        [((bearer & 0x1F) << 3) | ((direction & 0x01) << 2), 0x00, 0x00, 0x00]
    )
    c = CMAC(algorithms.AES(key))
    c.update(m_hdr + message)
    return c.finalize()[:4]


def _indep_ctr_nea2(key: bytes, count: int, bearer: int, direction: int, data: bytes) -> bytes:
    """Independent 128-NEA2 (AES-128-CTR) per 3GPP TS 33.501 §D.2.1."""
    icb = (
        struct.pack(">I", count & 0xFFFFFFFF)
        + bytes([((bearer & 0x1F) << 3) | ((direction & 0x01) << 2), 0x00, 0x00, 0x00])
        + b"\x00" * 8
    )
    enc = Cipher(algorithms.AES(key), modes.CTR(icb)).encryptor()
    return enc.update(data) + enc.finalize()


def test_1_unit_kdf_and_independent_cmac_three_messages():
    """Test 1: K_AMF/K_NASenc/K_NASint derivation and NAS MAC/ciphering match independent CMAC/CTR across 3 messages."""
    k_seaf = bytes.fromhex("0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef")
    supi_with_prefix = "imsi-001010000000001"
    supi_digits = b"001010000000001"
    abba = b"\x00\x00"

    # 1. Independent key derivations (TS 33.501 Annex A.7 & A.8)
    expected_k_amf = _indep_kdf(k_seaf, 0x6D, supi_digits, abba)
    expected_k_nas_enc = _indep_kdf(expected_k_amf, 0x69, b"\x01", b"\x02")[-16:]
    expected_k_nas_int = _indep_kdf(expected_k_amf, 0x69, b"\x02", b"\x02")[-16:]
    rrc_enc = _indep_kdf(expected_k_amf, 0x69, b"\x03", b"\x02")[-16:]
    rrc_int = _indep_kdf(expected_k_amf, 0x69, b"\x04", b"\x02")[-16:]

    amf_sec = NasSecurityContext.from_k_seaf(
        k_seaf=k_seaf,
        supi=supi_with_prefix,
        abba=abba,
        ciph_algo=NAS_ALG_128_NEA2,
        integ_algo=NAS_ALG_128_NIA2,
        ngksi=1,
    )
    ue_sec = NasSecurityContext.from_k_seaf(
        k_seaf=k_seaf,
        supi="001010000000001",
        abba=abba,
        ciph_algo=NAS_ALG_128_NEA2,
        integ_algo=NAS_ALG_128_NIA2,
        ngksi=1,
    )

    assert amf_sec.k_amf == expected_k_amf == ue_sec.k_amf
    assert amf_sec.k_nas_enc == expected_k_nas_enc == ue_sec.k_nas_enc
    assert amf_sec.k_nas_int == expected_k_nas_int == ue_sec.k_nas_int
    assert amf_sec.k_nas_enc != amf_sec.k_nas_int
    assert amf_sec.k_nas_enc != rrc_enc
    assert amf_sec.k_nas_int != rrc_int

    # -----------------------------------------------------------------------
    # Message 1: Security Mode Command (DL, header type 3, COUNT=0, NOT ciphered)
    # -----------------------------------------------------------------------
    smc_plain = build_security_mode_command(
        ngksi=1,
        ciph_algo=NAS_ALG_128_NEA2,
        integ_algo=NAS_ALG_128_NIA2,
        imeisv_req=1,
        rinmr=1,
    )
    smc_wire = amf_sec.protect_nas_pdu(
        plain_pdu=smc_plain,
        sec_hdr_type=SEC_HDR_INTEGRITY_NEW_CTX,
        direction=NAS_DIR_DOWNLINK,
    )
    assert smc_wire[0] == 0x7E
    assert smc_wire[1] == 0x03  # Security header type 3
    assert smc_wire[6] == 0x00  # SQN = 0
    assert smc_wire[7:] == smc_plain  # Header type 3 is NEVER ciphered

    expected_mac_1 = _indep_cmac_nia2(
        key=expected_k_nas_int,
        count=0,
        bearer=0,
        direction=1,  # Downlink
        message=b"\x00" + smc_plain,
    )
    assert smc_wire[2:6] == expected_mac_1
    assert amf_sec.dl_count == 1
    assert amf_sec.ul_count == 0

    unp_1, cnt_1, hdr_1 = ue_sec.unprotect_nas_pdu(
        smc_wire, direction=NAS_DIR_DOWNLINK, expected_sec_hdr=SEC_HDR_INTEGRITY_NEW_CTX
    )
    assert unp_1 == smc_plain and cnt_1 == 0 and hdr_1 == 3

    # -----------------------------------------------------------------------
    # Message 2: Security Mode Complete (UL, header type 4, COUNT=0, ciphered + integrity)
    # -----------------------------------------------------------------------
    reg_pdu = build_registration_request(mcc="001", mnc="01", msin="0000000001")
    smcp_plain = build_security_mode_complete(
        imeisv="1122334455667701",
        nas_container=reg_pdu,
    )
    smcp_wire = ue_sec.protect_nas_pdu(
        plain_pdu=smcp_plain,
        sec_hdr_type=SEC_HDR_INTEGRITY_CIPHERED_NEW_CTX,
        direction=NAS_DIR_UPLINK,
    )
    assert smcp_wire[0] == 0x7E
    assert smcp_wire[1] == 0x04  # Security header type 4
    assert smcp_wire[6] == 0x00  # SQN = 0 (unencrypted!)
    assert smcp_wire[7:] != smcp_plain  # Payload is ciphered

    expected_cipher_2 = _indep_ctr_nea2(
        key=expected_k_nas_enc,
        count=0,
        bearer=0,
        direction=0,  # Uplink
        data=smcp_plain,
    )
    assert smcp_wire[7:] == expected_cipher_2

    expected_mac_2 = _indep_cmac_nia2(
        key=expected_k_nas_int,
        count=0,
        bearer=0,
        direction=0,  # Uplink
        message=b"\x00" + expected_cipher_2,
    )
    assert smcp_wire[2:6] == expected_mac_2
    assert ue_sec.ul_count == 1

    unp_2, cnt_2, hdr_2 = amf_sec.unprotect_nas_pdu(
        smcp_wire, direction=NAS_DIR_UPLINK, expected_sec_hdr=SEC_HDR_INTEGRITY_CIPHERED_NEW_CTX
    )
    assert unp_2 == smcp_plain and cnt_2 == 0 and hdr_2 == 4

    # -----------------------------------------------------------------------
    # Message 3: Subsequent UL NAS message (UL, header type 2, COUNT=1, ciphered + integrity)
    # -----------------------------------------------------------------------
    ul_msg_3_plain = build_registration_request(mcc="001", mnc="01", msin="0000000001", ngksi=1)
    ul_msg_3_wire = ue_sec.protect_nas_pdu(
        plain_pdu=ul_msg_3_plain,
        sec_hdr_type=SEC_HDR_INTEGRITY_CIPHERED,
        direction=NAS_DIR_UPLINK,
    )
    assert ul_msg_3_wire[0] == 0x7E
    assert ul_msg_3_wire[1] == 0x02  # Security header type 2
    assert ul_msg_3_wire[6] == 0x01  # SQN = 1

    expected_cipher_3 = _indep_ctr_nea2(
        key=expected_k_nas_enc,
        count=1,
        bearer=0,
        direction=0,
        data=ul_msg_3_plain,
    )
    expected_mac_3 = _indep_cmac_nia2(
        key=expected_k_nas_int,
        count=1,
        bearer=0,
        direction=0,
        message=b"\x01" + expected_cipher_3,
    )
    assert ul_msg_3_wire[7:] == expected_cipher_3
    assert ul_msg_3_wire[2:6] == expected_mac_3
    assert ue_sec.ul_count == 2

    unp_3, cnt_3, hdr_3 = amf_sec.unprotect_nas_pdu(
        ul_msg_3_wire, direction=NAS_DIR_UPLINK, expected_sec_hdr=SEC_HDR_INTEGRITY_CIPHERED
    )
    assert unp_3 == ul_msg_3_plain and cnt_3 == 1 and hdr_3 == 2


def test_2_e2e_aka_to_smc_and_tshark_dissection(tmp_path, caplog):
    """Test 2: Full E2E flow (UDM + AUSF + AMF + gNB + AirProcess + UE) through SMC Complete + tshark."""
    async def _run():
        pcap_path = str(tmp_path / "t2_3_nas_smc_e2e.pcapng")
        writer = PcapNGWriter(pcap_path)
        trace_events = []

        def on_trace(ev):
            trace_events.append(ev)
            writer.write_event(ev)

        clock = LocalClock()
        clock.on_tick(0)

        udm = UdmServer(
            host=UDM_DEFAULT_IP,
            port=UDM_DEFAULT_PORT,
            subscribers_path="data/subscribers.yaml",
            trace_callback=on_trace,
        )
        await udm.start()

        ausf = AusfServer(
            host=AUSF_DEFAULT_IP,
            port=AUSF_DEFAULT_PORT,
            udm_url=f"http://{UDM_DEFAULT_IP}:{UDM_DEFAULT_PORT}",
            trace_callback=on_trace,
        )
        await ausf.start()

        amf = AmfN2Server(
            ip=AMF_DEFAULT_IP,
            port=AMF_DEFAULT_PORT,
            clock=clock,
            ausf_url=f"http://{AUSF_DEFAULT_IP}:{AUSF_DEFAULT_PORT}",
            trace_callback=on_trace,
        )
        await amf.start()

        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            air_port = s.getsockname()[1]
        air_proc = AirProcess(host="127.0.0.1", port=air_port, clock=clock)
        air_proc.start()

        gnb_n2 = GnbN2Client(
            gnb_id=1,
            local_ip="127.0.0.2",
            amf_ip=AMF_DEFAULT_IP,
            amf_port=AMF_DEFAULT_PORT,
            clock=clock,
            trace_callback=on_trace,
        )
        gnb_air = AirClient(entity_id="gnb1", entity_type="gnb", air_port=air_port, pci=1, local_clock=clock)
        ue_air = AirClient(entity_id="ue_1", entity_type="ue", air_port=air_port, pci=1, local_clock=clock)

        try:
            assert await gnb_n2.setup() is True
            gnb_air.connect()
            gnb_rrc = GnbRrcConnController(
                cell_id="gnb1",
                clock=clock,
                pci=1,
                trace_callback=on_trace,
                n2_client=gnb_n2,
                air_client=gnb_air,
            )

            usim = Usim(supi="imsi-001010000000001", subscribers_path="data/subscribers.yaml")
            ue_air.connect()
            ue_rrc = UeRrcConnController(
                ue_id="1",
                clock=clock,
                pci=1,
                usim=usim,
                air_client=ue_air,
                trace_callback=on_trace,
            )

            with caplog.at_level(logging.INFO):
                ue_rrc.start_connection()

                async def _wait_for_smc_complete():
                    while True:
                        if (
                            ue_rrc.nas
                            and ue_rrc.nas.nas_security_active
                            and amf.ue_contexts
                        ):
                            ctx = list(amf.ue_contexts.values())[0]
                            if ctx.nas_security_active:
                                return ctx
                        await asyncio.sleep(0.02)

                amf_ctx = await asyncio.wait_for(_wait_for_smc_complete(), timeout=5.0)

            assert ue_rrc.state == STATE_RRC_CONNECTED
            assert amf_ctx.nas_security_active is True
            assert ue_rrc.nas.nas_security_active is True
            assert amf_ctx.k_amf == ue_rrc.nas.k_amf
            assert amf_ctx.k_nas_enc == ue_rrc.nas.k_nas_enc
            assert amf_ctx.k_nas_int == ue_rrc.nas.k_nas_int
            assert amf_ctx.imeisv == "1122334455667701"
            assert amf_ctx.reg_request_raw == ue_rrc.nas.last_reg_request_pdu
            assert amf_ctx.t3560_handle is None

            # Verify no secret keys were logged at INFO level
            info_text = "\n".join(
                r.getMessage().lower() for r in caplog.records if r.levelno == logging.INFO
            )
            for secret_bytes in (usim.k, usim.opc, amf_ctx.k_nas_enc, amf_ctx.k_nas_int):
                assert secret_bytes.hex().lower() not in info_text, "Secret key leaked in INFO logs"

        finally:
            try:
                ue_air.close()
                gnb_air.close()
                air_proc.stop()
            except Exception:
                pass
            await gnb_n2.disconnect()
            await amf.stop()
            await ausf.stop()
            await udm.stop()
            writer.close()

        # Verify PCAPNG with tshark
        if os.path.exists(TSHARK):
            r_mal = subprocess.run([TSHARK, "-r", pcap_path, "-Y", "_ws.malformed"], capture_output=True, text=True)
            assert not r_mal.stdout.strip(), f"Found malformed packets in tshark: {r_mal.stdout}"

            r_warn = subprocess.run(
                [TSHARK, "-r", pcap_path, "-Y", "_ws.expert.severity >= 6291456"],
                capture_output=True,
                text=True,
            )
            assert not r_warn.stdout.strip(), f"Found tshark expert warnings: {r_warn.stdout}"

            r_smc = subprocess.run(
                [TSHARK, "-r", pcap_path, "-Y", "nas-5gs.mm.message_type == 0x5d", "-T", "fields", "-e", "nas-5gs.security_header_type"],
                capture_output=True,
                text=True,
            )
            assert r_smc.stdout.strip(), "tshark did not find NAS Security Mode Command (0x5d)"
            assert "3" in r_smc.stdout

            r_smcp_hdr = subprocess.run(
                [TSHARK, "-r", pcap_path, "-Y", "nas-5gs.security_header_type == 4", "-T", "fields", "-e", "frame.number"],
                capture_output=True,
                text=True,
            )
            assert r_smcp_hdr.stdout.strip(), "tshark did not find security header type 4 for SMC Complete"

            r_smcp_plain = subprocess.run(
                [TSHARK, "-r", pcap_path, "-Y", "nas-5gs.mm.message_type == 0x5e", "-T", "fields", "-e", "nas-5gs.mm.imeisv"],
                capture_output=True,
                text=True,
            )
            assert "1122334455667701" in r_smcp_plain.stdout

    asyncio.run(_run())


def test_3_negative_smc_bit_flip_reject_24_and_capabilities_mismatch_reject_23():
    """Test 3: Negative SMC cases:
    - 1-bit flip in SMC -> Security Mode Reject #24 (unprotected when no old context).
    - Replayed UE security capabilities mismatch -> Security Mode Reject #23.
    - Forbidden 5G-IA0 / disallowed 5G-EA0 / plain SMC -> Security Mode Reject #24.
    - Reject when an old NAS security context exists -> protected with old context (header type 2).
    """
    async def _run():
        clock = LocalClock()
        clock.on_tick(0)

        k_seaf = bytes(range(1, 33))
        usim = Usim(supi="imsi-001010000000001", subscribers_path="data/subscribers.yaml")
        ul_sent = []
        ue_nas = UeNas(usim=usim, clock=clock, send_ul_nas=ul_sent.append)
        ue_nas.k_seaf = k_seaf
        ue_nas.ngksi = 0
        ue_nas.record_registration_request(build_registration_request(mcc="001", mnc="01", msin="0000000001"))

        amf_auth = AmfAuthController(clock=clock)
        ctx = AmfUeContext(
            amf_ue_ngap_id=1,
            ran_ue_ngap_id=101,
            supi="imsi-001010000000001",
            ngksi=0,
            k_seaf=k_seaf,
            security_capabilities=dict(ue_nas.sent_ue_sec_cap),
        )

        dl_sent = []
        smc_wire = await amf_auth.initiate_smc(ctx, send_nas_callback=dl_sent.append)
        assert len(dl_sent) == 1 and dl_sent[0] == smc_wire

        # -------------------------------------------------------------------
        # 3a. Flip 1 bit in SMC (MAC byte, SQN byte, and last byte) -> Reject #24
        # -------------------------------------------------------------------
        for flip_idx in (2, 6, len(smc_wire) - 1):
            ul_sent.clear()
            tampered = bytearray(smc_wire)
            tampered[flip_idx] ^= 0x01
            resp = ue_nas.handle_dl_nas(bytes(tampered))
            assert resp is not None
            assert (resp[1] & 0x0F) == 0, "Reject without prior security context must be unprotected (header type 0)"
            rej_dec = decode_security_mode_reject(resp)
            assert rej_dec["msg_type"] == 0x5F
            assert rej_dec["cause"] == 24
            assert ue_nas.nas_security_active is False
            assert ue_nas.nas_sec_ctx is None

        # AMF handles the Reject #24
        rej_res = await amf_auth.handle_security_mode_reject(ctx, ul_sent[-1])
        assert rej_res["status"] == "REJECTED"
        assert rej_res["cause"] == 24
        assert ctx.smc_reject_cause == 24
        assert ctx.pending_nas_sec_ctx is None
        assert ctx.nas_security_active is False
        assert ctx.t3560_handle is None

        # -------------------------------------------------------------------
        # 3b. Replayed UE security capabilities mismatch (valid MAC!) -> Reject #23
        # -------------------------------------------------------------------
        ul_sent.clear()
        bad_cap = dict(ue_nas.sent_ue_sec_cap)
        bad_cap["5G-EA2_128"] = False
        smc_bad_cap = await amf_auth.initiate_smc(
            ctx,
            send_nas_callback=dl_sent.append,
            replayed_ue_sec_cap_override=bad_cap,
        )
        resp_23 = ue_nas.handle_dl_nas(smc_bad_cap)
        assert resp_23 is not None
        assert (resp_23[1] & 0x0F) == 0
        rej_23 = decode_security_mode_reject(resp_23)
        assert rej_23["msg_type"] == 0x5F
        assert rej_23["cause"] == 23
        assert ue_nas.nas_security_active is False

        amf_res_23 = await amf_auth.handle_security_mode_reject(ctx, resp_23)
        assert amf_res_23["cause"] == 23
        assert ctx.smc_reject_cause == 23

        # -------------------------------------------------------------------
        # 3c. Forbidden NIA0, disallowed NEA0, or plain SMC -> Reject #24
        # -------------------------------------------------------------------
        with pytest.raises(NasSecurityError) as exc_nia0_ctx:
            NasSecurityContext(k_amf=bytes(32), ciph_algo=0, integ_algo=NAS_ALG_NIA0)
        assert exc_nia0_ctx.value.cause == 24

        with pytest.raises(NasSecurityError) as exc_nia0_derive:
            derive_nas_keys(k_amf=bytes(32), ciph_algo=0, integ_algo=NAS_ALG_NIA0)
        assert exc_nia0_derive.value.cause == 24

        with pytest.raises(NasSecurityError):
            await amf_auth.initiate_smc(ctx, integ_algo=NAS_ALG_NIA0)

        # Craft an outer header type 3 SMC selecting NIA0
        smc_nia0_plain = build_security_mode_command(
            ngksi=0,
            ciph_algo=NAS_ALG_128_NEA2,
            integ_algo=NAS_ALG_NIA0,
            replayed_ue_sec_cap=ue_nas.sent_ue_sec_cap,
        )
        fake_smc_nia0 = b"\x7e\x03\x00\x00\x00\x00\x00" + smc_nia0_plain
        resp_nia0 = ue_nas.handle_dl_nas(fake_smc_nia0)
        assert decode_security_mode_reject(resp_nia0)["cause"] == 24

        # Plain SMC (sec_hdr == 0) must be rejected with #24
        resp_plain_smc = ue_nas.handle_dl_nas(smc_wire[7:])
        assert decode_security_mode_reject(resp_plain_smc)["cause"] == 24

        # Disallowed NEA0 when allow_nea0=False -> Reject #24
        ue_nas_no_nea0 = UeNas(usim=usim, clock=clock, allow_nea0=False)
        ue_nas_no_nea0.k_seaf = k_seaf
        smc_nea0 = await amf_auth.initiate_smc(ctx, ciph_algo=NAS_ALG_NEA0, integ_algo=NAS_ALG_128_NIA2)
        resp_nea0 = ue_nas_no_nea0.handle_dl_nas(smc_nea0)
        assert decode_security_mode_reject(resp_nea0)["cause"] == 24

        # -------------------------------------------------------------------
        # 3d. Reject when an old 5G NAS security context is already active
        # -------------------------------------------------------------------
        smc_valid = await amf_auth.initiate_smc(ctx, ciph_algo=NAS_ALG_128_NEA2, integ_algo=NAS_ALG_128_NIA2)
        smcp_wire = ue_nas.handle_dl_nas(smc_valid)
        assert (smcp_wire[1] & 0x0F) == SEC_HDR_INTEGRITY_CIPHERED_NEW_CTX
        # SMC Complete with security header type 2 instead of 4 must be rejected by AMF (kills C16)
        smcp_hdr2 = bytes([0x7E, SEC_HDR_INTEGRITY_CIPHERED]) + smcp_wire[2:]
        assert await amf_auth.handle_security_mode_complete(ctx, smcp_hdr2) is False
        assert await amf_auth.handle_security_mode_complete(ctx, smcp_wire) is True
        old_ue_ctx = ue_nas.nas_sec_ctx
        old_amf_ctx = ctx.nas_sec_ctx

        # Now send a new SMC with a flipped bit while old_ue_ctx is active
        ctx.k_amf = bytes(range(33, 65))
        smc_new = await amf_auth.initiate_smc(ctx)
        bad_smc_new = bytearray(smc_new)
        bad_smc_new[-1] ^= 0x01
        rej_protected = ue_nas.handle_dl_nas(bytes(bad_smc_new))
        assert rej_protected is not None
        assert (rej_protected[1] & 0x0F) == SEC_HDR_INTEGRITY_CIPHERED, (
            "Reject when old NAS security context exists must be protected with old context (header type 2)"
        )
        assert ue_nas.nas_sec_ctx is old_ue_ctx

        # AMF verifies protected Reject using old_amf_ctx and keeps old_amf_ctx active
        res_old = await amf_auth.handle_security_mode_reject(ctx, rej_protected)
        assert res_old["status"] == "REJECTED" and res_old["cause"] == 24
        assert ctx.nas_sec_ctx is old_amf_ctx
        assert ctx.nas_security_active is True

        # Unprotected Security Mode Reject when old context IS active must be discarded!
        plain_rej_when_active = build_security_mode_reject(cause=24)
        res_unprot = await amf_auth.handle_security_mode_reject(ctx, plain_rej_when_active)
        assert res_unprot["status"] == "DISCARDED"

        # Protected Security Mode Reject with corrupted MAC when old context is active must be discarded!
        bad_prot_rej = bytearray(rej_protected)
        bad_prot_rej[2] ^= 0x01
        res_bad_mac = await amf_auth.handle_security_mode_reject(ctx, bytes(bad_prot_rej))
        assert res_bad_mac["status"] == "DISCARDED"

        # -------------------------------------------------------------------
        # 3e. Missing mandatory context fields (P179, P180, missing IMEISV)
        # -------------------------------------------------------------------
        ctx_no_supi = AmfUeContext(amf_ue_ngap_id=2, ran_ue_ngap_id=102, supi=None, ngksi=0, k_seaf=k_seaf)
        with pytest.raises(ValueError, match="SUPI"):
            await amf_auth.initiate_smc(ctx_no_supi)

        ue_no_reg = UeNas(usim=usim, clock=clock)
        ue_no_reg.k_seaf = k_seaf
        ctx_no_reg = AmfUeContext(
            amf_ue_ngap_id=3,
            ran_ue_ngap_id=103,
            supi="imsi-001010000000001",
            ngksi=0,
            k_seaf=k_seaf,
            security_capabilities=dict(ue_no_reg.sent_ue_sec_cap),
        )
        smc_no_reg = await amf_auth.initiate_smc(ctx_no_reg)
        resp_no_reg = ue_no_reg.handle_dl_nas(smc_no_reg)
        assert resp_no_reg is not None and (resp_no_reg[1] & 0x0F) == 0
        assert decode_security_mode_reject(resp_no_reg)["cause"] == 24
        assert ue_no_reg.nas_security_active is False

        usim_no_imeisv = Usim(supi="imsi-001010000000001", k=bytes(16), opc=bytes(16), imeisv=None)
        ue_no_imeisv = UeNas(usim=usim_no_imeisv, clock=clock, imeisv=None)
        ue_no_imeisv.k_seaf = k_seaf
        ue_no_imeisv.record_registration_request(ue_nas.last_reg_request_pdu)
        with pytest.raises(ValueError, match="IMEISV"):
            ue_no_imeisv.handle_dl_nas(await amf_auth.initiate_smc(ctx_no_reg))

        import tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False, encoding="utf-8") as tf:
            tf.write(
                "subscribers:\n"
                "  - supi: imsi-001010000000009\n"
                "    k: 465b5ce8b199b49faa5f0a2ee238a6bc\n"
                "    opc: cd63cb71954a9f4e48a5994e37a02baf\n"
                "    sqn: '000000000002'\n"
            )
            tf_path = tf.name
        try:
            with pytest.raises(ValueError, match="imeisv"):
                Usim(supi="imsi-001010000000009", subscribers_path=tf_path)
        finally:
            os.remove(tf_path)

        # -------------------------------------------------------------------
        # 3f. Second SMC changing ciphering algorithm to 5G-EA0 rejected by UE
        # (Review 28 §4.2 / P183): AMF must keep existing context (ciph=2),
        # receive Reject without DISCARDED, and subsequent DL NAS is decrypted correctly.
        # -------------------------------------------------------------------
        ue_no_ea0 = UeNas(usim=usim, clock=clock, allow_nea0=False)
        ue_no_ea0.k_seaf = k_seaf
        ue_no_ea0.record_registration_request(ue_nas.last_reg_request_pdu)
        ctx_rekey = AmfUeContext(
            amf_ue_ngap_id=5,
            ran_ue_ngap_id=105,
            supi="imsi-001010000000001",
            ngksi=0,
            k_seaf=k_seaf,
            security_capabilities=dict(ue_no_ea0.sent_ue_sec_cap),
        )
        smc1 = await amf_auth.initiate_smc(ctx_rekey, ciph_algo=NAS_ALG_128_NEA2, integ_algo=NAS_ALG_128_NIA2)
        smcp1 = ue_no_ea0.handle_dl_nas(smc1)
        assert await amf_auth.handle_security_mode_complete(ctx_rekey, smcp1) is True
        assert (ctx_rekey.nas_sec_ctx.ciph_algo, ue_no_ea0.nas_sec_ctx.ciph_algo) == (2, 2)

        # Second SMC for same (ngKSI, K_AMF) attempts to switch to 5G-EA0
        smc2 = await amf_auth.initiate_smc(ctx_rekey, ciph_algo=NAS_ALG_NEA0)
        rej2 = ue_no_ea0.handle_dl_nas(smc2)
        assert rej2 is not None
        res2 = await amf_auth.handle_security_mode_reject(ctx_rekey, rej2)
        assert res2["status"] == "REJECTED"
        assert res2["cause"] == 24
        assert (ctx_rekey.nas_sec_ctx.ciph_algo, ue_no_ea0.nas_sec_ctx.ciph_algo) == (2, 2)

        # Subsequent DL NAS message from AMF must be encrypted with NEA2 and decrypt properly
        dl_pdu = b"\x7e\x00\x54\x00"
        dl_wire = amf_auth.protect_dl_nas(ctx_rekey, dl_pdu)
        assert (dl_wire[1] & 0x0F) == SEC_HDR_INTEGRITY_CIPHERED
        ue_no_ea0.handle_dl_nas(dl_wire)
        assert ue_no_ea0.dl_nas_received[-1] == dl_pdu

        # -------------------------------------------------------------------
        # 3g (Review 29 §4.2): Pending security context synchronization & anti-replay
        # (a) SMC thứ hai đang chờ, AMF gửi 2 DL bằng ngữ cảnh đang chạy, UE trả Complete,
        #     DL kế tiếp có COUNT lớn hơn mọi COUNT đã dùng (bắt E3).
        # (b) UL đã nhận dưới ngữ cảnh cũ, sau SMC đổi thuật toán, phát lại đúng byte đó -> AMF bỏ (bắt E2).
        # -------------------------------------------------------------------
        # Step b1: UE transmits UL under existing context, AMF verifies and records COUNT
        ul_pdu_a = b"\x7e\x00\x54\xaa"
        ul_wire_a = ue_no_ea0.send_protected_ul_nas(ul_pdu_a)
        assert amf_auth.unprotect_ul_nas(ctx_rekey, ul_wire_a) == ul_pdu_a

        # Step a1: Initiate SMC 3 (creates pending context linked to existing running context)
        smc3 = await amf_auth.initiate_smc(ctx_rekey, ciph_algo=NAS_ALG_128_NEA2, integ_algo=NAS_ALG_128_NIA2)
        assert ctx_rekey.pending_nas_sec_ctx is not None

        # Step a2: While SMC 3 is pending, AMF transmits 2 DL messages using running active context
        dl_mid1 = amf_auth.protect_dl_nas(ctx_rekey, b"\x7e\x00\x54\x01")
        dl_mid2 = amf_auth.protect_dl_nas(ctx_rekey, b"\x7e\x00\x54\x02")
        count_dl_mid2 = ctx_rekey.nas_sec_ctx.dl_count - 1
        assert dl_mid2[6] > dl_mid1[6]

        # Step a3: UE processes SMC 3 and returns Complete
        smcp3 = ue_no_ea0.handle_dl_nas(smc3)
        assert smcp3 is not None
        assert await amf_auth.handle_security_mode_complete(ctx_rekey, smcp3) is True
        assert ctx_rekey.pending_nas_sec_ctx is None

        # Step a4: Next DL NAS under promoted context must have COUNT strictly greater than dl_mid2 (catches E3)
        dl_next = amf_auth.protect_dl_nas(ctx_rekey, b"\x7e\x00\x54\x03")
        count_dl_next = ctx_rekey.nas_sec_ctx.dl_count - 1
        assert count_dl_next > count_dl_mid2, f"Next DL COUNT {count_dl_next} must be > mid2 COUNT {count_dl_mid2}"
        assert dl_next[6] > dl_mid2[6]
        ue_no_ea0.handle_dl_nas(dl_next)
        assert ue_no_ea0.dl_nas_received[-1] == b"\x7e\x00\x54\x03"

        # Step b2: Replay exact byte ul_wire_a sent under old context -> AMF must discard as replay (catches E2)
        assert amf_auth.unprotect_ul_nas(ctx_rekey, ul_wire_a) is None
        with pytest.raises(NasSecurityError) as exc_replay:
            ctx_rekey.nas_sec_ctx.unprotect_nas_pdu(ul_wire_a, direction=NAS_DIR_UPLINK)
        assert exc_replay.value.reason in ("REPLAY", "anti_replay")

    asyncio.run(_run())


def test_4_nas_count_increment_sqn_overflow_anti_replay_and_t3560():
    """Test 4: NAS COUNT progression, SQN rollover 255 -> 0 overflow, anti-replay, and T3560 SMC timer."""
    async def _run():
        clock = LocalClock()
        clock.on_tick(0)

        k_seaf = bytes(range(10, 42))
        usim = Usim(supi="imsi-001010000000001", subscribers_path="data/subscribers.yaml")
        ul_sent = []
        ue_nas = UeNas(usim=usim, clock=clock, send_ul_nas=ul_sent.append)
        ue_nas.k_seaf = k_seaf
        ue_nas.record_registration_request(
            build_registration_request(mcc="001", mnc="01", msin="0000000001", ngksi=7)
        )

        amf_auth = AmfAuthController(clock=clock)
        ctx = AmfUeContext(
            amf_ue_ngap_id=10,
            ran_ue_ngap_id=110,
            supi="imsi-001010000000001",
            ngksi=2,
            k_seaf=k_seaf,
            security_capabilities=dict(ue_nas.sent_ue_sec_cap),
        )

        # Activate NAS security via SMC -> SMC Complete
        smc_wire = await amf_auth.initiate_smc(ctx)
        smcp_wire = ue_nas.handle_dl_nas(smc_wire)
        assert await amf_auth.handle_security_mode_complete(ctx, smcp_wire) is True

        # After SMC Complete (COUNT 0), UE UL COUNT is 1 and DL COUNT is 0
        assert ue_nas.nas_sec_ctx.ul_count == 1
        assert ue_nas.nas_sec_ctx.dl_count == 0
        assert ctx.nas_sec_ctx.dl_count == 1
        assert ctx.nas_sec_ctx.ul_count == 0

        # -------------------------------------------------------------------
        # 4a. UL NAS COUNT increments strictly (1, 2, 3) and DL COUNT is independent
        # -------------------------------------------------------------------
        ul_frames = []
        for expected_sqn in (1, 2, 3):
            plain = build_registration_request(mcc="001", mnc="01", msin="0000000001", ngksi=expected_sqn)
            wire = ue_nas.send_protected_ul_nas(plain)
            assert wire[6] == expected_sqn
            ul_frames.append((wire, plain, expected_sqn))

            unp = amf_auth.unprotect_ul_nas(ctx, wire)
            assert unp == plain
            assert ctx.nas_sec_ctx.get_rx_count(NAS_DIR_UPLINK) == expected_sqn

        assert ue_nas.nas_sec_ctx.ul_count == 4
        assert ue_nas.nas_sec_ctx.dl_count == 0

        # -------------------------------------------------------------------
        # 4b. Anti-replay and MAC verification before decryption
        # -------------------------------------------------------------------
        # Replay latest UL frame (COUNT=3) -> rejected
        assert amf_auth.unprotect_ul_nas(ctx, ul_frames[-1][0]) is None
        # Replay earlier UL frame (COUNT=1) -> rejected
        assert amf_auth.unprotect_ul_nas(ctx, ul_frames[0][0]) is None
        # Replay SMC Complete (COUNT=0) -> rejected
        assert amf_auth.unprotect_ul_nas(ctx, smcp_wire) is None
        # Replay captured SMC (P178: COUNT=0 already seen) -> UE discards without resetting UL COUNT (stays 4)
        ul_len_before_replay = len(ul_sent)
        assert ue_nas.handle_dl_nas(smc_wire) is None
        assert len(ul_sent) == ul_len_before_replay
        assert ue_nas.nas_sec_ctx.ul_count == 4

        # Verify MAC failure does NOT invoke compute_nea2 decryption
        import emu5g.nas.security as sec_mod
        nea2_calls = []
        orig_nea2 = sec_mod.compute_nea2
        sec_mod.compute_nea2 = lambda *a, **kw: (nea2_calls.append(1), orig_nea2(*a, **kw))[1]
        try:
            plain_4 = build_registration_request(mcc="001", mnc="01", msin="0000000001", ngksi=4)
            wire_4 = ue_nas.send_protected_ul_nas(plain_4)
            nea2_calls.clear()

            corrupt_4 = bytearray(wire_4)
            corrupt_4[-1] ^= 0x01
            assert amf_auth.unprotect_ul_nas(ctx, bytes(corrupt_4)) is None
            assert len(nea2_calls) == 0, "Decryption must NOT run when MAC verification fails"

            # Valid wire_4 still succeeds because failed MAC did not consume COUNT=4
            assert amf_auth.unprotect_ul_nas(ctx, wire_4) == plain_4
            assert len(nea2_calls) == 1
        finally:
            sec_mod.compute_nea2 = orig_nea2

        # DL protection and anti-replay on UE side
        dl_plain = build_identity_request(id_type=1)
        dl_wire = amf_auth.protect_dl_nas(ctx, dl_plain)
        n_rx_before = len(ue_nas.dl_nas_received)
        ue_nas.handle_dl_nas(dl_wire)
        assert len(ue_nas.dl_nas_received) == n_rx_before + 1
        # Replay same DL frame -> discarded
        ue_nas.handle_dl_nas(dl_wire)
        assert len(ue_nas.dl_nas_received) == n_rx_before + 1
        # Corrupted DL MAC -> discarded
        bad_dl = bytearray(amf_auth.protect_dl_nas(ctx, dl_plain))
        bad_dl[2] ^= 0x01
        ue_nas.handle_dl_nas(bytes(bad_dl))
        assert len(ue_nas.dl_nas_received) == n_rx_before + 1
        # Unprotected non-exempt DL NAS (e.g. Configuration Update Command 0x54) -> discarded
        ue_nas.handle_dl_nas(b"\x7e\x00\x54\x00")
        assert len(ue_nas.dl_nas_received) == n_rx_before + 1
        # Unprotected previously-exempt DL NAS after SMC Complete (P176: Auth Reject, Auth Request, Identity Request) -> discarded!
        assert is_plain_nas_allowed(0x58, NAS_DIR_DOWNLINK, security_active=False) is True
        assert is_plain_nas_allowed(0x58, NAS_DIR_DOWNLINK, security_active=True) is False
        assert is_plain_nas_allowed(0x5F, NAS_DIR_UPLINK, security_active=False) is True
        assert is_plain_nas_allowed(0x5F, NAS_DIR_UPLINK, security_active=True) is False
        ul_before = len(ul_sent)
        ue_nas.state = "5GMM-REGISTERED-INITIATED"
        assert ue_nas.handle_dl_nas(build_authentication_reject()) is None
        assert usim.is_valid is True
        assert ue_nas.state == "5GMM-REGISTERED-INITIATED"
        assert ue_nas.handle_dl_nas(build_authentication_request(ngksi=0, rand=bytes(16), autn=bytes(16))) is None
        assert ue_nas.handle_dl_nas(build_identity_request(id_type=1)) is None
        assert len(ul_sent) == ul_before
        assert len(ue_nas.dl_nas_received) == n_rx_before + 1
        # Unprotected UL NAS after SMC Complete (P177: UL NAS Transport, Security Mode Reject, Auth Response) -> discarded by AMF!
        assert amf_auth.unprotect_ul_nas(ctx, b"\x7e\x00\x67\x00") is None
        assert amf_auth.unprotect_ul_nas(ctx, build_security_mode_reject(cause=24)) is None
        assert amf_auth.unprotect_ul_nas(ctx, build_authentication_response(bytes(16))) is None
        assert (await amf_auth.handle_security_mode_reject(ctx, build_security_mode_reject(cause=24)))["status"] == "DISCARDED"
        assert (await amf_auth.handle_authentication_response(ctx, build_authentication_response(bytes(16)))) is False

        # -------------------------------------------------------------------
        # 4c. SQN rollover 255 -> 0 increments 16-bit overflow on both sides
        # -------------------------------------------------------------------
        ue_nas.nas_sec_ctx.ul_count = 254
        for expected_count, expected_ov, expected_sqn in ((254, 0, 254), (255, 0, 255), (256, 1, 0), (257, 1, 1)):
            p = build_registration_request(mcc="001", mnc="01", msin="0000000001", ngksi=expected_sqn % 7)
            w = ue_nas.send_protected_ul_nas(p)
            assert w[6] == expected_sqn
            unp = amf_auth.unprotect_ul_nas(ctx, w)
            assert unp == p
            assert ctx.nas_sec_ctx.get_rx_count(NAS_DIR_UPLINK) == expected_count
            assert ctx.nas_sec_ctx._rx_overflow[NAS_DIR_UPLINK] == expected_ov

        assert ue_nas.nas_sec_ctx.ul_overflow == 1
        assert ue_nas.nas_sec_ctx.ul_sqn == 2
        assert ue_nas.nas_sec_ctx.ul_count == 258

        # -------------------------------------------------------------------
        # 4d. T3560 timer for SMC retransmits 4 times (total 5) then aborts
        # -------------------------------------------------------------------
        clock_t = LocalClock()
        clock_t.on_tick(0)
        amf_t = AmfAuthController(clock=clock_t)
        ctx_t = AmfUeContext(
            amf_ue_ngap_id=99,
            ran_ue_ngap_id=199,
            supi="imsi-001010000000002",
            ngksi=0,
            k_seaf=k_seaf,
        )
        # Establish an active running security context first (Review 29 §4.2c)
        active_ctx = NasSecurityContext(
            k_amf=bytes(32),
            ciph_algo=NAS_ALG_128_NEA2,
            integ_algo=NAS_ALG_128_NIA2,
        )
        ctx_t.nas_sec_ctx = active_ctx
        ctx_t.nas_security_active = True
        ctx_t.sec_ctx_by_key[(0, bytes(32))] = active_ctx
        ctx_t.k_amf = bytes(32)

        smc_tx_log = []
        await amf_t.initiate_smc(ctx_t, send_nas_callback= lambda b: smc_tx_log.append((clock_t.now_ms(), b)))
        assert len(smc_tx_log) == 1 and smc_tx_log[0][0] == 0
        assert ctx_t.pending_nas_sec_ctx is not None
        assert ctx_t.nas_sec_ctx is active_ctx

        for t in range(10, 31000, 10):
            clock_t.on_tick(t)

        assert [t for t, _ in smc_tx_log] == [0, 6000, 12000, 18000, 24000]
        assert [b[6] for _, b in smc_tx_log] == [0, 1, 2, 3, 4]
        assert ctx_t.t3560_count == 5
        assert ctx_t.state == "5GMM-DEREGISTERED"
        assert ctx_t.pending_nas_sec_ctx is None, "pending_nas_sec_ctx must be None after 5th T3560 expiry (catches E7)"
        assert ctx_t.nas_sec_ctx is active_ctx, "Active security context must remain unchanged"

    asyncio.run(_run())
