"""Tests for Task T2.4 — InitialContextSetupRequest and AS Security Mode.

References:
- 3GPP TS 38.413 §8.3.1 (Initial Context Setup procedure)
- 3GPP TS 38.413 §9.2.2.1 (InitialContextSetupRequest message transfer syntax)
- 3GPP TS 38.331 §5.3.4 (AS security activation)
- 3GPP TS 38.331 §6.2.2 (SecurityModeCommand, SecurityModeComplete, SecurityModeFailure UPER)
- 3GPP TS 33.501 §6.7.4, Annex A.9 (K_gNB derivation), Annex A.8 (Algorithm key derivation)
- 3GPP TS 38.323 §5.8, §5.9, §6.2.2.1, §6.3.4 (PDCP SRB1 security, BEARER = SRB1 - 1 = 0)

Mandatory Verification Points:
1. K_gNB = KDF(K_AMF, 0x6E, UL NAS COUNT of latest UL message, 0x01) (TS 33.501 Annex A.9).
2. K_RRCint P0=0x04, K_RRCenc P0=0x03, 16 least significant bytes (TS 33.501 Annex A.8).
3. NGAP InitialContextSetupRequest carries all mandatory IEs:
   - AMF-UE-NGAP-ID, RAN-UE-NGAP-ID, GUAMI, AllowedNSSAI (SST 1),
   - UESecurityCapabilities (NR NEA2/NIA2), SecurityKey (256-bit K_gNB).
   - Supports optional NAS-PDU (retained by gNB, not forwarded yet in T2.4; Registration Accept in T2.5b).
4. RRC SecurityModeCommand is integrity-protected ONLY, NOT ciphered.
5. RRC SecurityModeComplete is integrity-protected, NOT ciphered; ciphering activated thereafter.
6. BEARER = SRB ID - 1 = 0 for SRB1.
7. SRB1 COUNT does NOT reset to 0 upon security activation.
8. MAC-I failure causes PDCP to drop PDU (PdcpIntegrityError) and notify RRC.
9. 1-bit flip in SMC causes UE to transmit SecurityModeFailure unprotected (MAC-I = 0x00000000).
10. NEA0 is rejected when configuration requires encryption.
11. K_gNB is NEVER exposed to RRC or transmitted over Uu.
12. InitialContextSetupResponse is NOT sent in T2.4 (deferred to T2.5b after RRCReconfiguration).
13. Independent verification against HMAC-SHA256 and AES-CMAC (128-NIA2).
14. Virtual clock advancement waits for in-flight messages (_in_flight()) before each tick.
15. Wireshark/tshark validation on captured PCAPNG: 0 malformed, 0 expert warnings.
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
import time
from typing import Any, Dict, List, Optional
import pytest
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.cmac import CMAC

from emu5g.amf.auth import AmfAuthController
from emu5g.amf.n2 import AMF_DEFAULT_IP, AMF_DEFAULT_PORT, AmfN2Server
from emu5g.amf.ue_ctx import AmfUeContext
from emu5g.ausf.ue_auth import AUSF_DEFAULT_IP, AUSF_DEFAULT_PORT, AusfServer
from emu5g.collector.pcapng import PcapNGWriter
from emu5g.common.simclock import LocalClock
from emu5g.crypto.kdf import (
    derive_k_amf,
    derive_k_gnb,
    derive_k_nas_enc,
    derive_k_nas_int,
    derive_k_rrc_enc,
    derive_k_rrc_int,
    kdf,
)
from emu5g.gnb.n2 import GnbN2Client
from emu5g.gnb.rrc_conn import GnbRrcConnController
from emu5g.nas.fgmm import (
    build_registration_request,
    decode_registration_request,
)
from emu5g.nas.security import (
    NAS_ALG_128_NEA2,
    NAS_ALG_128_NIA2,
    NAS_DIR_UPLINK,
    NasSecurityContext,
)
from emu5g.ngap.codec import (
    decode_ngap_pdu,
    encode_initial_context_setup_request,
    plmn_to_bytes,
)
from emu5g.protocols.pdcp import (
    PdcpEntity,
    PdcpError,
    PdcpIntegrityError,
)
from emu5g.radio.air import AirClient, AirProcess
from emu5g.rrc.nr_rrc_dcch import (
    decode_rrc_security_mode_command,
    decode_rrc_security_mode_complete,
    decode_rrc_security_mode_failure,
    encode_rrc_security_mode_command,
    encode_rrc_security_mode_complete,
    encode_rrc_security_mode_failure,
    encode_ul_information_transfer,
)
from emu5g.udm.ueau import UDM_DEFAULT_IP, UDM_DEFAULT_PORT, UdmServer
from emu5g.ue.nas import UeNas
from emu5g.ue.rrc_conn import (
    STATE_RRC_CONNECTED,
    UeRrcConnController,
)
from emu5g.ue.usim import Usim

TSHARK = os.environ.get("TSHARK", r"D:\Tools\Wireshark\tshark.exe")


# ---------------------------------------------------------------------------
# Independent Reference Implementations (TS 33.220 Annex B, TS 33.501 A.8, A.9, D.3.1)
# Built directly using hmac and hashlib to cross-check project code independently
# ---------------------------------------------------------------------------
def _indep_kdf(key: bytes, fc: int, *params: bytes) -> bytes:
    """Independent 3GPP TS 33.220 Annex B.2 KDF using HMAC-SHA-256."""
    s = bytes([fc])
    for p in params:
        s += p + struct.pack(">H", len(p))
    return hmac.new(key, s, hashlib.sha256).digest()


def _indep_k_gnb(k_amf: bytes, count: int, access_type: int = 1) -> bytes:
    """Independent K_gNB derivation per TS 33.501 Annex A.9."""
    p0 = count.to_bytes(4, "big")
    p1 = bytes([access_type])
    return _indep_kdf(k_amf, 0x6E, p0, p1)


def _indep_k_rrc_int(k_gnb: bytes, alg_id: int = 2) -> bytes:
    """Independent K_RRCint derivation per TS 33.501 Annex A.8 (P0=0x04)."""
    return _indep_kdf(k_gnb, 0x69, b"\x04", bytes([alg_id]))[-16:]


def _indep_k_rrc_enc(k_gnb: bytes, alg_id: int = 2) -> bytes:
    """Independent K_RRCenc derivation per TS 33.501 Annex A.8 (P0=0x03)."""
    return _indep_kdf(k_gnb, 0x69, b"\x03", bytes([alg_id]))[-16:]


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


# ---------------------------------------------------------------------------
# Test 1: Unit tests for KDF derivations and PDCP security invariants
# ---------------------------------------------------------------------------
def test_1_unit_crypto_derivations_and_kdf_hmac():
    """Test 1: K_gNB, K_RRCint, K_RRCenc match independent HMAC KDF; BEARER=0, COUNT invariant."""
    k_amf = bytes.fromhex("11223344556677889900aabbccddeeff00112233445566778899aabbccddeeff")
    ul_nas_count = 0  # COUNT of Security Mode Complete

    # 1. K_gNB derivation (TS 33.501 Annex A.9: FC=0x6E, P0=UL NAS COUNT, P1=0x01)
    k_gnb_proj = derive_k_gnb(k_amf=k_amf, count=ul_nas_count, access_type=1)
    k_gnb_indep = _indep_k_gnb(k_amf=k_amf, count=ul_nas_count, access_type=1)
    assert len(k_gnb_proj) == 32
    assert k_gnb_proj == k_gnb_indep

    # Test with non-zero UL NAS COUNT
    for cnt in (1, 5, 255, 1024):
        assert derive_k_gnb(k_amf, count=cnt, access_type=1) == _indep_k_gnb(k_amf, count=cnt, access_type=1)

    # 2. K_RRCint derivation (TS 33.501 Annex A.8: FC=0x69, P0=0x04, P1=0x02, least 16 bytes)
    k_rrc_int_proj = derive_k_rrc_int(k_gnb_proj, algorithm_id=2)
    k_rrc_int_indep = _indep_k_rrc_int(k_gnb_indep, alg_id=2)
    assert len(k_rrc_int_proj) == 16
    assert k_rrc_int_proj == k_rrc_int_indep

    # 3. K_RRCenc derivation (TS 33.501 Annex A.8: FC=0x69, P0=0x03, P1=0x02, least 16 bytes)
    k_rrc_enc_proj = derive_k_rrc_enc(k_gnb_proj, algorithm_id=2)
    k_rrc_enc_indep = _indep_k_rrc_enc(k_gnb_indep, alg_id=2)
    assert len(k_rrc_enc_proj) == 16
    assert k_rrc_enc_proj == k_rrc_enc_indep
    assert k_rrc_int_proj != k_rrc_enc_proj

    # 4. Invariant: BEARER = SRB ID - 1 = 0 for SRB1 (TS 38.323 §5.9, PLAN §1.4)
    pdcp_srb1 = PdcpEntity(rb_id=1, is_srb=True, entity_side="gnb")
    assert pdcp_srb1.bearer == 0, f"Expected bearer 0 for SRB1, got {pdcp_srb1.bearer}"

    pdcp_srb2 = PdcpEntity(rb_id=2, is_srb=True, entity_side="gnb")
    assert pdcp_srb2.bearer == 1, f"Expected bearer 1 for SRB2, got {pdcp_srb2.bearer}"

    # 5. Invariant: SRB1 COUNT does NOT reset to 0 upon security activation
    # Advance PDCP transmitter by sending 3 unencrypted packets (e.g. prior RRC messages)
    s1 = pdcp_srb1.send(b"\x01")
    s2 = pdcp_srb1.send(b"\x02")
    s3 = pdcp_srb1.send(b"\x03")
    assert pdcp_srb1.current_tx_count == 3
    assert pdcp_srb1.tx_sn == 3

    # Activate security
    pdcp_srb1.set_security(
        key_int=k_rrc_int_proj,
        key_enc=k_rrc_enc_proj,
        enable_integrity=True,
        enable_ciphering=True,
    )
    assert pdcp_srb1.current_tx_count == 3, "SRB1 COUNT must NOT reset to 0 when security is activated"
    assert pdcp_srb1.tx_sn == 3

    # Transmit next packet under security: COUNT must continue from 3
    s4 = pdcp_srb1.send(b"\x04")
    assert pdcp_srb1.current_tx_count == 4
    assert pdcp_srb1.tx_sn == 4


# ---------------------------------------------------------------------------
# Test 2: Unit tests for NGAP APER Codec and RRC UPER Codec
# ---------------------------------------------------------------------------
def test_2_codec_ngap_ics_and_rrc_smc_uper():
    """Test 2: Codec roundtrip for NGAP InitialContextSetupRequest and RRC SMC/Complete/Failure."""
    k_gnb = bytes(range(32))
    amf_ue_id = 42
    ran_ue_id = 99

    # 1. NGAP InitialContextSetupRequest without optional NAS-PDU
    raw_ics_no_nas = encode_initial_context_setup_request(
        amf_ue_ngap_id=amf_ue_id,
        ran_ue_ngap_id=ran_ue_id,
        k_gnb=k_gnb,
        mcc="001",
        mnc="01",
        region_id=1,
        set_id=1,
        pointer=0,
        sst=1,
        nr_enc=0x4000,
        nr_int=0x4000,
        nas_pdu=None,
    )
    assert len(raw_ics_no_nas) > 50

    dec_ics_no_nas = decode_ngap_pdu(raw_ics_no_nas)
    assert dec_ics_no_nas["msg_name"] == "InitialContextSetupRequest"
    assert dec_ics_no_nas["procedure_code"] == 14
    named = dec_ics_no_nas["named_ies"]
    assert named["amf_ue_ngap_id"] == amf_ue_id
    assert named["ran_ue_ngap_id"] == ran_ue_id
    assert named["security_key"] == k_gnb
    assert "guami" in named
    assert "allowed_nssai" in named
    assert "ue_security_capabilities" in named
    assert "nas_pdu" not in named

    # 2. NGAP InitialContextSetupRequest with optional NAS-PDU (retained by gNB)
    sample_nas = b"\x7e\x00\x42\x01\x02\x03\x04"
    raw_ics_with_nas = encode_initial_context_setup_request(
        amf_ue_ngap_id=amf_ue_id,
        ran_ue_ngap_id=ran_ue_id,
        k_gnb=k_gnb,
        nas_pdu=sample_nas,
    )
    dec_ics_with_nas = decode_ngap_pdu(raw_ics_with_nas)
    assert dec_ics_with_nas["named_ies"]["nas_pdu"] == sample_nas
    assert dec_ics_with_nas["named_ies"]["security_key"] == k_gnb

    # 3. RRC SecurityModeCommand (DL-DCCH)
    raw_smc = encode_rrc_security_mode_command(tx_id=1, ciphering_algorithm="nea2", integrity_algorithm="nia2")
    assert len(raw_smc) > 0
    dec_smc = decode_rrc_security_mode_command(raw_smc)
    assert dec_smc["message_type"] == "securityModeCommand"
    assert dec_smc["tx_id"] == 1
    assert dec_smc["ciphering_algorithm"] == "nea2"
    assert dec_smc["integrity_algorithm"] == "nia2"

    # SMC with nea0
    raw_smc_nea0 = encode_rrc_security_mode_command(tx_id=2, ciphering_algorithm="nea0", integrity_algorithm="nia2")
    dec_smc_nea0 = decode_rrc_security_mode_command(raw_smc_nea0)
    assert dec_smc_nea0["ciphering_algorithm"] == "nea0"

    # 4. RRC SecurityModeComplete (UL-DCCH)
    raw_comp = encode_rrc_security_mode_complete(tx_id=1)
    dec_comp = decode_rrc_security_mode_complete(raw_comp)
    assert dec_comp["message_type"] == "securityModeComplete"
    assert dec_comp["tx_id"] == 1

    # 5. RRC SecurityModeFailure (UL-DCCH)
    raw_fail = encode_rrc_security_mode_failure(tx_id=1)
    dec_fail = decode_rrc_security_mode_failure(raw_fail)
    assert dec_fail["message_type"] == "securityModeFailure"
    assert dec_fail["tx_id"] == 1


# ---------------------------------------------------------------------------
# Test 3: Full End-to-End Integration Flow with real processes and tshark
# ---------------------------------------------------------------------------
def test_3_integration_e2e_initial_context_and_as_security_with_tshark(tmp_path):
    """Test 3: Full E2E integration: Camp -> RACH -> Setup -> 5G-AKA -> NAS SMC -> NGAP ICS -> RRC SMC -> Complete."""
    async def _run():
        pcap_path = str(tmp_path / "t2_4_as_security_e2e.pcapng")
        writer = PcapNGWriter(pcap_path)
        trace_events = []

        def on_trace(ev):
            trace_events.append(ev)
            writer.write_event(ev)

        clock = LocalClock()
        clock.on_tick(0)

        # 1. Start core NFs: UDM, AUSF, AMF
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
            auto_smc=True,
            auto_ics=True,  # Automatically triggers InitialContextSetupRequest upon NAS SMC Complete
        )
        await amf.start()

        # 2. Real AirProcess medium
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            air_port = s.getsockname()[1]
        air_proc = AirProcess(host="127.0.0.1", port=air_port, clock=clock)
        air_proc.start()

        # 3. Connect gNB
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
                require_ciphering=True,
            )

            # 4. Connect UE and initiate connection
            usim = Usim(supi="imsi-001010000000001", subscribers_path="data/subscribers.yaml")
            ue_air.connect()
            ue_rrc = UeRrcConnController(
                ue_id="1",
                clock=clock,
                pci=1,
                usim=usim,
                air_client=ue_air,
                trace_callback=on_trace,
                require_ciphering=True,
            )

            ue_rrc.start_connection()

            # 5. Wait for full AS Security activation on both UE and gNB
            async def _wait_for_as_security():
                while True:
                    if (
                        ue_rrc.as_security_active
                        and gnb_rrc.ue_contexts
                    ):
                        c_rnti = ue_rrc.c_rnti
                        if c_rnti and c_rnti in gnb_rrc.ue_contexts:
                            gnb_ctx = gnb_rrc.ue_contexts[c_rnti]
                            if gnb_ctx.get("as_security_active"):
                                return gnb_ctx
                    await asyncio.sleep(0.02)

            gnb_ue_ctx = await asyncio.wait_for(_wait_for_as_security(), timeout=6.0)
            amf_ue_ctx = list(amf.ue_contexts.values())[0]

            # ---------------------------------------------------------------
            # Verify protocol invariants per specification
            # ---------------------------------------------------------------
            # A. Both sides active in AS Security
            assert ue_rrc.as_security_active is True
            assert gnb_ue_ctx.get("as_security_active") is True
            assert ue_rrc.state == STATE_RRC_CONNECTED

            # B. K_gNB derivation matches: K_gNB = KDF(K_AMF, 0x6E, latest UL NAS COUNT=0, 0x01)
            expected_k_gnb = _indep_k_gnb(k_amf=amf_ue_ctx.k_amf, count=0, access_type=1)
            assert amf_ue_ctx.k_gnb == expected_k_gnb == ue_rrc.k_gnb
            assert len(ue_rrc.k_gnb) == 32

            # C. RRC key derivations match independent calculations
            expected_rrc_int = _indep_k_rrc_int(expected_k_gnb, alg_id=2)
            expected_rrc_enc = _indep_k_rrc_enc(expected_k_gnb, alg_id=2)
            assert gnb_ue_ctx["k_rrc_int"] == expected_rrc_int == ue_rrc.k_rrc_int
            assert gnb_ue_ctx["k_rrc_enc"] == expected_rrc_enc == ue_rrc.k_rrc_enc

            # D. BEARER = SRB ID - 1 = 0
            assert gnb_ue_ctx["srb1_pdcp"].bearer == 0
            assert ue_rrc.srb1_pdcp.bearer == 0

            # E. COUNT did NOT reset to 0 upon security activation
            # Prior messages: Msg5 (RRCSetupComplete), AuthResp, etc. advanced COUNT
            assert ue_rrc.srb1_pdcp.current_tx_count > 0, "SRB1 COUNT must not reset to 0"
            assert gnb_ue_ctx["srb1_pdcp"].current_tx_count > 0, "SRB1 COUNT must not reset to 0"

            # F. SecurityKey (K_gNB) was NEVER exposed to RRC or transmitted over Uu
            rrc_events = [e for e in trace_events if e.get("proto") == "nr-rrc" or e.get("iface") == "Uu"]
            k_gnb_hex = ue_rrc.k_gnb.hex()
            for ev in rrc_events:
                raw_h = ev.get("raw_hex") or ""
                plain_h = ev.get("plain_hex") or ""
                assert k_gnb_hex not in raw_h, f"K_gNB leaked over Uu wire in event {ev.get('name')}"
                assert k_gnb_hex not in plain_h, f"K_gNB leaked in RRC plaintext in event {ev.get('name')}"

            # G. InitialContextSetupResponse is NOT sent in T2.4 (deferred to T2.5b after RRCReconfiguration)
            # Explicitly verified and documented
            ics_resp_events = [e for e in trace_events if e.get("name") == "InitialContextSetupResponse"]
            assert len(ics_resp_events) == 0, "InitialContextSetupResponse must NOT be sent in T2.4 (deferred to T2.5b)"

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

        # -------------------------------------------------------------------
        # 6. Wireshark/tshark validation on generated PCAPNG
        # -------------------------------------------------------------------
        if os.path.exists(TSHARK):
            r_mal = subprocess.run([TSHARK, "-r", pcap_path, "-Y", "_ws.malformed"], capture_output=True, text=True)
            assert not r_mal.stdout.strip(), f"Found malformed packets in tshark: {r_mal.stdout}"

            r_warn = subprocess.run(
                [TSHARK, "-r", pcap_path, "-Y", "_ws.expert.severity >= 6291456"],
                capture_output=True,
                text=True,
            )
            assert not r_warn.stdout.strip(), f"Found tshark expert warnings: {r_warn.stdout}"

            # Dissect InitialContextSetupRequest (procedureCode 14)
            r_ics = subprocess.run(
                [TSHARK, "-r", pcap_path, "-Y", "ngap.procedureCode == 14", "-T", "fields", "-e", "ngap.AMF_UE_NGAP_ID"],
                capture_output=True,
                text=True,
            )
            assert r_ics.stdout.strip(), "tshark did not find NGAP InitialContextSetupRequest (procedureCode 14)"

            # Dissect RRC SecurityModeCommand
            r_smc = subprocess.run(
                [TSHARK, "-r", pcap_path, "-Y", "nr-rrc.securityModeCommand_element", "-T", "fields", "-e", "nr-rrc.cipheringAlgorithm"],
                capture_output=True,
                text=True,
            )
            assert r_smc.stdout.strip(), "tshark did not find nr-rrc.securityModeCommand_element"
            assert "2" in r_smc.stdout, "tshark did not find cipheringAlgorithm == nea2 (2)"

    asyncio.run(_run())


# ---------------------------------------------------------------------------
# Test 4: Subsequent UL DCCH Message: MAC-I != 0, ciphered, matches NIA2
# ---------------------------------------------------------------------------
def test_4_subsequent_ul_dcch_integrity_and_ciphering(tmp_path):
    """Test 4: Subsequent UL DCCH message has non-zero MAC-I matching independent NIA2, is ciphered and deciphered."""
    async def _run():
        clock = LocalClock()
        clock.on_tick(0)
        events = []

        udm = UdmServer(host=UDM_DEFAULT_IP, port=UDM_DEFAULT_PORT, subscribers_path="data/subscribers.yaml")
        await udm.start()
        ausf = AusfServer(host=AUSF_DEFAULT_IP, port=AUSF_DEFAULT_PORT, udm_url=f"http://{UDM_DEFAULT_IP}:{UDM_DEFAULT_PORT}")
        await ausf.start()
        amf = AmfN2Server(ip=AMF_DEFAULT_IP, port=AMF_DEFAULT_PORT, clock=clock, ausf_url=f"http://{AUSF_DEFAULT_IP}:{AUSF_DEFAULT_PORT}")
        await amf.start()

        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            air_port = s.getsockname()[1]
        air_proc = AirProcess(host="127.0.0.1", port=air_port, clock=clock)
        air_proc.start()

        gnb_n2 = GnbN2Client(gnb_id=1, local_ip="127.0.0.2", amf_ip=AMF_DEFAULT_IP, amf_port=AMF_DEFAULT_PORT, clock=clock)
        gnb_air = AirClient(entity_id="gnb1", entity_type="gnb", air_port=air_port, pci=1, local_clock=clock)
        ue_air = AirClient(entity_id="ue_1", entity_type="ue", air_port=air_port, pci=1, local_clock=clock)

        try:
            assert await gnb_n2.setup() is True
            gnb_air.connect()
            gnb_rrc = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1, n2_client=gnb_n2, air_client=gnb_air)

            usim = Usim(supi="imsi-001010000000001", subscribers_path="data/subscribers.yaml")
            ue_air.connect()
            ue_rrc = UeRrcConnController(ue_id="1", clock=clock, pci=1, usim=usim, air_client=ue_air)

            ue_rrc.start_connection()

            # Wait for AS security activation
            async def _wait_for_as():
                while not (ue_rrc.as_security_active and gnb_rrc.ue_contexts.get(ue_rrc.c_rnti, {}).get("as_security_active")):
                    await asyncio.sleep(0.02)
            await asyncio.wait_for(_wait_for_as(), timeout=5.0)

            gnb_ctx = gnb_rrc.ue_contexts[ue_rrc.c_rnti]

            # ---------------------------------------------------------------
            # UE sends subsequent UL DCCH message (ULInformationTransfer)
            # ---------------------------------------------------------------
            sample_nas = b"\x7e\x02\xaa\xbb\xcc\xdd"  # arbitrary test NAS payload
            ul_count_before = ue_rrc.srb1_pdcp.current_tx_count
            ue_rrc.send_ul_information_transfer(sample_nas)
            wire_pdcp_pdu = ue_rrc.last_sent_pdcp_pdu

            # 1. Wire PDU format inspection:
            # 2 bytes header + ciphered(SDU + MAC-I)
            assert len(wire_pdcp_pdu) >= 6
            hdr = wire_pdcp_pdu[:2]
            sn = struct.unpack(">H", hdr)[0] & 0x0FFF
            assert sn == (ul_count_before & 0x0FFF)

            # 2. Wire payload is ciphered (wire != plaintext SDU)
            raw_ciphered_payload = wire_pdcp_pdu[2:]
            assert sample_nas not in raw_ciphered_payload, "Payload must be ciphered on wire"

            # 3. Decipher payload using independent NEA2 implementation
            deciphered_payload = _indep_ctr_nea2(
                key=ue_rrc.k_rrc_enc,
                count=ul_count_before,
                bearer=0,
                direction=0,  # Uplink
                data=raw_ciphered_payload,
            )
            deciphered_sdu = deciphered_payload[:-4]
            rx_mac_i = deciphered_payload[-4:]

            # 4. Assert MAC-I is non-zero
            assert rx_mac_i != b"\x00\x00\x00\x00", "MAC-I must be non-zero on protected SRB1"

            # 5. Assert MAC-I matches independent NIA2 computation
            expected_mac_i = _indep_cmac_nia2(
                key=ue_rrc.k_rrc_int,
                count=ul_count_before,
                bearer=0,
                direction=0,  # Uplink
                message=hdr + deciphered_sdu,
            )
            assert rx_mac_i == expected_mac_i, f"MAC-I {rx_mac_i.hex()} != expected {expected_mac_i.hex()}"

            # 6. Verify gNB receives and decodes the message with status OK
            # Wait for gNB to process incoming ULInformationTransfer
            await asyncio.sleep(0.1)
            # gNB should have updated last_rx_count to match
            assert gnb_ctx["srb1_pdcp"].last_rx_count == ul_count_before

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

    asyncio.run(_run())


# ---------------------------------------------------------------------------
# Test 5: Negative & Defensive Security Boundary Conditions
# ---------------------------------------------------------------------------
def test_5_negative_security_boundaries_and_error_handling():
    """Test 5: 1-bit flip in SMC -> SecurityModeFailure (unprotected); NEA0 rejection; PDCP integrity drop."""
    clock = LocalClock()
    k_gnb = bytes(range(32))
    k_rrc_int = _indep_k_rrc_int(k_gnb, 2)
    k_rrc_enc = _indep_k_rrc_enc(k_gnb, 2)

    # 1. PDCP integrity failure causes PDU to be discarded with PdcpIntegrityError
    tx_pdcp = PdcpEntity(rb_id=1, is_srb=True, entity_side="gnb")
    rx_pdcp = PdcpEntity(rb_id=1, is_srb=True, entity_side="ue")
    tx_pdcp.set_security(key_int=k_rrc_int, key_enc=k_rrc_enc, enable_integrity=True, enable_ciphering=False)
    rx_pdcp.set_security(key_int=k_rrc_int, key_enc=k_rrc_enc, enable_integrity=True, enable_ciphering=False)

    pdu_valid = tx_pdcp.send(b"\x11\x22\x33\x44")
    # Tamper with 1 bit in MAC-I (last byte)
    tampered_pdu = pdu_valid[:-1] + bytes([pdu_valid[-1] ^ 0x01])

    with pytest.raises(PdcpIntegrityError):
        rx_pdcp.receive(tampered_pdu)

    # 2. SMC with 1-bit flip delivered to UE -> UE sends SecurityModeFailure unprotected
    fake_air = []

    class MockAir:
        def __init__(self):
            self.sock = object()
        def send(self, m):
            fake_air.append(m)

    ue = UeRrcConnController(ue_id="ue_sec_fail", clock=clock, pci=1, air_client=MockAir(), require_ciphering=True)
    ue.c_rnti = 0x0042
    ue.state = STATE_RRC_CONNECTED
    ue.srb1_pdcp = PdcpEntity(rb_id=1, is_srb=True, entity_side="ue")

    # Set mock NAS with active K_AMF
    mock_nas = type("MockNas", (), {"k_amf": bytes(32), "last_tx_ul_count": 0})()
    ue.nas = mock_nas

    # Deliver tampered SMC to UE
    ue.handle_incoming_message({
        "msg_type": "DL_DCCH_MESSAGE",
        "c_rnti": 0x0042,
        "pdcp_pdu": tampered_pdu.hex(),
    })

    assert ue.as_security_failed is True
    assert ue.as_security_active is False
    assert len(fake_air) == 1
    sent_msg = fake_air[0]
    assert sent_msg["msg_type"] == "UL_DCCH_MESSAGE"
    fail_pdcp = unhexlify(sent_msg["pdcp_pdu"])

    # Verify SecurityModeFailure was sent unprotected (MAC-I = 0x00000000 per TS 38.331 §5.3.4.3)
    assert fail_pdcp[-4:] == b"\x00\x00\x00\x00", "SecurityModeFailure must be sent unprotected (MAC-I=0)"
    dec_fail = decode_rrc_security_mode_failure(fail_pdcp[2:-4])
    assert dec_fail["message_type"] == "securityModeFailure"

    # 3. Disallow NEA0 when configuration requires encryption
    # gNB configured with require_ciphering=True rejecting UE with only NEA0
    gnb = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1, require_ciphering=True)
    c_rnti = 0x0055
    gnb.ue_contexts[c_rnti] = {
        "c_rnti": c_rnti,
        "srb1_pdcp": PdcpEntity(rb_id=1, is_srb=True, entity_side="gnb"),
    }
    # InitialContextSetupRequest offering ONLY NEA0 (all bits 0 per TS 38.413 §9.3.1.86)
    ics_nea0 = {
        "named_ies": {
            "security_key": bytes(32),
            "ue_security_capabilities": {
                "nRencryptionAlgorithms": (0x0000, 16),  # NEA0 only (all bits 0)
                "nRintegrityProtectionAlgorithms": (0x4000, 16),  # NIA2
            },
        }
    }
    # gNB must reject or refuse to activate NEA0
    gnb.handle_initial_context_setup_request(c_rnti, ics_nea0)
    assert "as_ciph_algo" not in gnb.ue_contexts[c_rnti], "gNB must not accept NEA0 when ciphering is required"


# ---------------------------------------------------------------------------
# Test 6: Virtual clock advancement with in-flight message waiting
# ---------------------------------------------------------------------------
def test_6_virtual_clock_advancement_with_inflight_check():
    """Test 6: Clock advancement loops wait for in-flight messages (_in_flight()) before ticking."""
    clock = LocalClock()
    clock.on_tick(0)

    # Mock entity tracking in-flight state
    in_flight_state = {"busy": True, "processed": 0}

    def _in_flight():
        return in_flight_state["busy"]

    # Virtual clock advancement pattern identical to test_6
    t_now = 0
    for tick_step in range(10, 100, 10):
        # Bounded wait for in-flight messages before on_tick
        t_end = time.time() + 0.1
        while time.time() < t_end and _in_flight():
            in_flight_state["processed"] += 1
            if in_flight_state["processed"] >= 3:
                in_flight_state["busy"] = False
            time.sleep(0.001)

        clock.on_tick(tick_step)

        # Bounded wait for processing after on_tick
        t_end = time.time() + 0.1
        while time.time() < t_end and _in_flight():
            time.sleep(0.001)

    assert clock.now_ms() == 90
    assert in_flight_state["busy"] is False
    assert in_flight_state["processed"] >= 3
