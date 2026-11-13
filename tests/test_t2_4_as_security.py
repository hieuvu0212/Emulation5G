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
from emu5g.nas.fgmm import build_security_mode_complete
from emu5g.nas.security import (
    NAS_ALG_128_NEA2,
    NAS_ALG_128_NIA2,
    NAS_DIR_DOWNLINK,
    NAS_DIR_UPLINK,
    NasSecurityContext,
    SEC_HDR_INTEGRITY_CIPHERED,
    SEC_HDR_INTEGRITY_CIPHERED_NEW_CTX,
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
    encode_dl_information_transfer,
)
from emu5g.udm.ueau import UDM_DEFAULT_IP, UDM_DEFAULT_PORT, UdmServer
from emu5g.ue.nas import UeNas
from emu5g.ue.rrc_conn import (
    STATE_RRC_CONNECTED,
    UeRrcConnController,
)
from emu5g.ue.usim import Usim

TSHARK = os.environ.get("TSHARK", r"D:\Tools\Wireshark\tshark.exe")


class MockNas:
    def __init__(self, k_amf=bytes(range(32)), last_tx_ul_count=0):
        self.k_amf = k_amf
        self.last_tx_ul_count = last_tx_ul_count
        self.dl = []

    def handle_dl_nas(self, b):
        self.dl.append(b)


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

            # Dissect UESecurityCapabilities in InitialContextSetupRequest (procedureCode 14)
            r_caps = subprocess.run(
                [TSHARK, "-r", pcap_path, "-Y", "ngap.procedureCode == 14", "-V"],
                capture_output=True,
                text=True,
            )
            assert "128-NEA2: Supported" in r_caps.stdout, f"tshark did not find 128-NEA2: Supported in ICS:\n{r_caps.stdout}"
            assert "128-NEA1: Not supported" in r_caps.stdout, f"tshark did not find 128-NEA1: Not supported in ICS:\n{r_caps.stdout}"
            assert "128-NIA2: Supported" in r_caps.stdout, f"tshark did not find 128-NIA2: Supported in ICS:\n{r_caps.stdout}"
            assert "128-NIA1: Not supported" in r_caps.stdout, f"tshark did not find 128-NIA1: Not supported in ICS:\n{r_caps.stdout}"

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

    # 2. SMC with 1-bit flip in RRC payload delivered to UE -> UE sends SecurityModeFailure unprotected
    k_amf = bytes(range(32))
    k_gnb_test5 = derive_k_gnb(k_amf=k_amf, count=0, access_type=1)
    k_rrc_int_test5 = derive_k_rrc_int(k_gnb_test5, algorithm_id=2)
    k_rrc_enc_test5 = derive_k_rrc_enc(k_gnb_test5, algorithm_id=2)

    gnb_pdcp = PdcpEntity(rb_id=1, is_srb=True, entity_side="gnb")
    gnb_pdcp.set_security(
        key_int=k_rrc_int_test5,
        key_enc=k_rrc_enc_test5,
        enable_integrity=True,
        enable_ciphering=False,
    )
    smc_rrc = encode_rrc_security_mode_command(
        tx_id=1,
        ciphering_algorithm="nea2",
        integrity_algorithm="nia2",
    )
    valid_smc_pdu = gnb_pdcp.send(smc_rrc)
    # Tamper with 1 bit in MAC-I field (last byte) so ciphering/integrity algos are intact but MAC-I check fails
    tampered_smc_pdu = valid_smc_pdu[:-1] + bytes([valid_smc_pdu[-1] ^ 0x01])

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
    ue.nas = MockNas(k_amf=k_amf, last_tx_ul_count=0)

    # Deliver tampered SMC to UE
    ue.handle_incoming_message({
        "msg_type": "DL_DCCH_MESSAGE",
        "c_rnti": 0x0042,
        "pdcp_pdu": tampered_smc_pdu.hex(),
    })

    assert ue.as_security_failed is True
    assert ue.as_security_active is False
    assert ue.srb1_pdcp.integrity_enabled is False, "PDCP UE after Failure must have integrity_enabled=False"
    assert len(fake_air) == 1, "UE must send SecurityModeFailure when SMC MAC-I check fails (catches F14)"
    sent_msg = fake_air[0]
    assert sent_msg["msg_type"] == "UL_DCCH_MESSAGE"
    fail_pdcp = unhexlify(sent_msg["pdcp_pdu"])

    # Verify SecurityModeFailure was sent unprotected (MAC-I = 0x00000000 per TS 38.331 §5.3.4.3)
    assert fail_pdcp[-4:] == b"\x00\x00\x00\x00", "SecurityModeFailure must be sent unprotected (MAC-I=0)"
    dec_fail = decode_rrc_security_mode_failure(fail_pdcp[2:-4])
    assert dec_fail["message_type"] == "securityModeFailure"

    # Verify _send_security_mode_failure explicitly resets integrity_enabled even if previously enabled (catches F7)
    ue_f7 = UeRrcConnController(ue_id="ue_f7", clock=clock, pci=1, air_client=MockAir(), require_ciphering=True)
    ue_f7.srb1_pdcp = PdcpEntity(rb_id=1, is_srb=True, entity_side="ue")
    ue_f7.srb1_pdcp.set_security(key_int=k_rrc_int_test5, enable_integrity=True)
    fake_air.clear()
    ue_f7._send_security_mode_failure(tx_id=1)
    fail_pdu_f7 = unhexlify(fake_air[0]["pdcp_pdu"])
    assert fail_pdu_f7[-4:] == b"\x00\x00\x00\x00", "SecurityModeFailure must be sent unprotected (catches F7)"

    # Verify gNB receives the Failure when smc_pending is True via real handle_initial_context_setup_request
    gnb_fail = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1, air_client=MockAir(), require_ciphering=True)
    gnb_fail.ue_contexts[0x0042] = {
        "c_rnti": 0x0042,
        "ue_id": "ue_sec_fail",
        "srb1_pdcp": gnb_pdcp,
    }
    ics_test5 = encode_initial_context_setup_request(
        amf_ue_ngap_id=1, ran_ue_ngap_id=1, k_gnb=k_gnb_test5,
        mcc="001", mnc="01", region_id=1, set_id=1, pointer=0, sst=1,
        nr_enc=0x4000, nr_int=0x4000,
    )
    gnb_fail.handle_initial_context_setup_request(0x0042, decode_ngap_pdu(ics_test5))
    assert gnb_fail.ue_contexts[0x0042].get("smc_pending") is True
    r_fail = gnb_fail.handle_ul_dcch({"c_rnti": 0x0042, "ue_id": "ue_sec_fail", "pdcp_pdu": sent_msg["pdcp_pdu"]})
    assert r_fail is not None and r_fail["status"] == "FAILURE"
    assert gnb_fail.ue_contexts[0x0042]["as_security_failed"] is True
    assert gnb_fail.ue_contexts[0x0042]["smc_pending"] is False
    assert gnb_pdcp.integrity_enabled is False

    # 3. Disallow NEA0 when configuration requires encryption (TS 38.413 §9.3.1.86 bitmap)
    gnb = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1, require_ciphering=True)
    c_rnti = 0x0055
    gnb.ue_contexts[c_rnti] = {
        "c_rnti": c_rnti,
        "srb1_pdcp": PdcpEntity(rb_id=1, is_srb=True, entity_side="gnb"),
    }
    ics_nea0 = {
        "named_ies": {
            "security_key": bytes(32),
            "ue_security_capabilities": {
                "nRencryptionAlgorithms": (0x0000, 16),  # NEA0 only (all bits 0)
                "nRintegrityProtectionAlgorithms": (0x4000, 16),  # NIA2
            },
        }
    }
    gnb.handle_initial_context_setup_request(c_rnti, ics_nea0)
    assert "as_ciph_algo" not in gnb.ue_contexts[c_rnti], "gNB must not accept NEA0 when ciphering is required"

    # 4. UE receives SMC offering NEA0 when require_ciphering=True -> returns SecurityModeFailure (catches F9)
    gnb_pdcp_nea0 = PdcpEntity(rb_id=1, is_srb=True, entity_side="gnb")
    gnb_pdcp_nea0.set_security(key_int=k_rrc_int_test5, key_enc=k_rrc_enc_test5, enable_integrity=True, enable_ciphering=False)
    smc_nea0_rrc = encode_rrc_security_mode_command(tx_id=2, ciphering_algorithm="nea0", integrity_algorithm="nia2")
    pdu_nea0 = gnb_pdcp_nea0.send(smc_nea0_rrc)
    fake_air.clear()
    ue_nea0 = UeRrcConnController(ue_id="ue_nea0", clock=clock, pci=1, air_client=MockAir(), require_ciphering=True)
    ue_nea0.c_rnti = 0x0043
    ue_nea0.state = STATE_RRC_CONNECTED
    ue_nea0.srb1_pdcp = PdcpEntity(rb_id=1, is_srb=True, entity_side="ue")
    ue_nea0.nas = MockNas(k_amf=k_amf, last_tx_ul_count=0)
    ue_nea0.handle_incoming_message({"msg_type": "DL_DCCH_MESSAGE", "c_rnti": 0x0043, "pdcp_pdu": pdu_nea0.hex()})
    assert ue_nea0.as_security_failed is True
    assert len(fake_air) == 1, "UE must reject NEA0 when require_ciphering=True (catches F9)"

    # 5. UE receives SMC offering NIA1 -> returns SecurityModeFailure (catches F10)
    gnb_pdcp_nia1 = PdcpEntity(rb_id=1, is_srb=True, entity_side="gnb")
    k_rrc_int_nia1 = derive_k_rrc_int(k_gnb_test5, algorithm_id=1)
    gnb_pdcp_nia1.set_security(key_int=k_rrc_int_nia1, key_enc=k_rrc_enc_test5, enable_integrity=True, enable_ciphering=False)
    smc_nia1_rrc = encode_rrc_security_mode_command(tx_id=3, ciphering_algorithm="nea2", integrity_algorithm="nia1")
    pdu_nia1 = gnb_pdcp_nia1.send(smc_nia1_rrc)
    fake_air.clear()
    ue_nia1 = UeRrcConnController(ue_id="ue_nia1", clock=clock, pci=1, air_client=MockAir(), require_ciphering=True)
    ue_nia1.c_rnti = 0x0044
    ue_nia1.state = STATE_RRC_CONNECTED
    ue_nia1.srb1_pdcp = PdcpEntity(rb_id=1, is_srb=True, entity_side="ue")
    ue_nia1.nas = MockNas(k_amf=k_amf, last_tx_ul_count=0)
    ue_nia1.handle_incoming_message({"msg_type": "DL_DCCH_MESSAGE", "c_rnti": 0x0044, "pdcp_pdu": pdu_nia1.hex()})
    assert ue_nia1.as_security_failed is True
    assert len(fake_air) == 1, "UE must reject non-NIA2 integrity algorithm (catches F10)"

    # 6. Negative checks for gNB SMC Complete / Failure transitions (catches G1..G4)
    # G1: Unprotected Failure arriving when gNB is NOT pending SMC -> discarded, no as_security_failed
    gnb_g1 = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1, require_ciphering=True)
    gnb_g1.ue_contexts[0x0081] = {
        "c_rnti": 0x0081,
        "ue_id": "ue_g1",
        "srb1_pdcp": PdcpEntity(rb_id=1, is_srb=True, entity_side="gnb"),
        "smc_pending": False,
    }
    unprot_fail_pdu = PdcpEntity(rb_id=1, is_srb=True, entity_side="ue").send(encode_rrc_security_mode_failure(tx_id=1))
    r_g1 = gnb_g1.handle_ul_dcch({"c_rnti": 0x0081, "ue_id": "ue_g1", "pdcp_pdu": unprot_fail_pdu.hex()})
    assert r_g1 is None, "gNB must drop unprotected Failure when not pending SMC (catches G1)"
    assert gnb_g1.ue_contexts[0x0081].get("as_security_failed") is not True, "gNB must not set as_security_failed when not pending SMC (catches G1)"

    # G2: Failure with non-zero MAC-I arriving when gNB is pending SMC -> discarded
    gnb_g2 = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1, air_client=MockAir(), require_ciphering=True)
    gnb_g2.ue_contexts[0x0082] = {
        "c_rnti": 0x0082,
        "ue_id": "ue_g2",
        "srb1_pdcp": PdcpEntity(rb_id=1, is_srb=True, entity_side="gnb"),
    }
    ics_g2 = encode_initial_context_setup_request(
        amf_ue_ngap_id=1, ran_ue_ngap_id=1, k_gnb=k_gnb_test5,
        mcc="001", mnc="01", region_id=1, set_id=1, pointer=0, sst=1,
        nr_enc=0x4000, nr_int=0x4000,
    )
    gnb_g2.handle_initial_context_setup_request(0x0082, decode_ngap_pdu(ics_g2))
    assert gnb_g2.ue_contexts[0x0082].get("smc_pending") is True
    fail_bad_mac = unprot_fail_pdu[:-4] + b"\x00\x00\x00\x01"
    r_g2 = gnb_g2.handle_ul_dcch({"c_rnti": 0x0082, "ue_id": "ue_g2", "pdcp_pdu": fail_bad_mac.hex()})
    assert r_g2 is None, "gNB must drop Failure with non-zero MAC-I on unprotected path (catches G2)"
    assert gnb_g2.ue_contexts[0x0082].get("as_security_failed") is not True, "gNB must not accept Failure with non-zero MAC-I (catches G2)"

    # G3: Complete arriving before ICS (when gNB is NOT pending SMC) -> dropped, subsequent ULInformationTransfer forwarded to AMF
    gnb_g3 = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1, require_ciphering=True)
    gnb_g3.ue_contexts[0x0083] = {
        "c_rnti": 0x0083,
        "ue_id": "ue_g3",
        "srb1_pdcp": PdcpEntity(rb_id=1, is_srb=True, entity_side="gnb"),
        "smc_pending": False,
    }
    ue_pdcp_g3 = PdcpEntity(rb_id=1, is_srb=True, entity_side="ue")
    unexp_comp_pdu = ue_pdcp_g3.send(encode_rrc_security_mode_complete(tx_id=1))
    r_g3 = gnb_g3.handle_ul_dcch({"c_rnti": 0x0083, "ue_id": "ue_g3", "pdcp_pdu": unexp_comp_pdu.hex()})
    assert r_g3 is None, "gNB must drop Complete when not pending SMC (catches G3)"
    assert gnb_g3.ue_contexts[0x0083].get("as_security_active") is not True, "gNB must not activate AS security on unexpected Complete (catches G3)"
    # Subsequent ULInformationTransfer dispatched to AMF
    ul_transfer_rrc = encode_ul_information_transfer(dedicated_nas_bytes=b"\x7e\x00\x43\x00")
    ul_transfer_pdu = ue_pdcp_g3.send(ul_transfer_rrc)
    r_ul = gnb_g3.handle_ul_dcch({"c_rnti": 0x0083, "ue_id": "ue_g3", "pdcp_pdu": ul_transfer_pdu.hex()})
    assert r_ul is not None and r_ul.get("status") == "OK", "Subsequent ULInformationTransfer must be dispatched to AMF"
    assert r_ul.get("dedicated_nas") == b"\x7e\x00\x43\x00"

    # G4: Complete with mismatched tx_id arriving when gNB is pending SMC -> dropped
    gnb_g4 = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1, air_client=MockAir(), require_ciphering=True)
    gnb_g4.ue_contexts[0x0084] = {
        "c_rnti": 0x0084,
        "ue_id": "ue_g4",
        "srb1_pdcp": PdcpEntity(rb_id=1, is_srb=True, entity_side="gnb"),
    }
    gnb_g4.handle_initial_context_setup_request(0x0084, decode_ngap_pdu(ics_g2))
    assert gnb_g4.ue_contexts[0x0084].get("smc_tx_id") == 1
    ue_pdcp_g4 = PdcpEntity(rb_id=1, is_srb=True, entity_side="ue")
    ue_pdcp_g4.set_security(key_int=k_rrc_int_test5, enable_integrity=True, enable_ciphering=False)
    comp_tx2_pdu = ue_pdcp_g4.send(encode_rrc_security_mode_complete(tx_id=2))
    r_g4 = gnb_g4.handle_ul_dcch({"c_rnti": 0x0084, "ue_id": "ue_g4", "pdcp_pdu": comp_tx2_pdu.hex()})
    assert r_g4 is None, "gNB must drop Complete with mismatched tx_id (catches G4)"
    assert gnb_g4.ue_contexts[0x0084].get("as_security_active") is not True, "gNB must not activate AS security on mismatched tx_id (catches G4)"

    # 7. DLInformationTransfer MAC-I failure outside SMC does NOT cause Failure (catches G7)
    fake_air_g7 = []
    class MockAirG7:
        def __init__(self):
            self.sock = object()
        def send(self, m):
            fake_air_g7.append(m)

    ue_g7 = UeRrcConnController(ue_id="ue_g7", clock=clock, pci=1, air_client=MockAirG7(), require_ciphering=True)
    ue_g7.c_rnti = 0x0092
    ue_g7.state = STATE_RRC_CONNECTED
    ue_g7.srb1_pdcp = PdcpEntity(rb_id=1, is_srb=True, entity_side="ue")
    ue_g7.srb1_pdcp.set_security(key_int=k_rrc_int_test5, key_enc=k_rrc_enc_test5, enable_integrity=True, enable_ciphering=True)
    ue_g7.as_security_active = True
    mock_nas_g7 = MockNas(k_amf=k_amf)
    ue_g7.nas = mock_nas_g7

    # gNB transmits DLInformationTransfer ciphered and integrity protected
    gnb_pdcp_g7 = PdcpEntity(rb_id=1, is_srb=True, entity_side="gnb")
    gnb_pdcp_g7.set_security(key_int=k_rrc_int_test5, key_enc=k_rrc_enc_test5, enable_integrity=True, enable_ciphering=True)
    valid_dl_rrc = encode_dl_information_transfer(dedicated_nas_bytes=b"\x7e\x00\x55\xaa")
    valid_dl_pdu = gnb_pdcp_g7.send(valid_dl_rrc)

    # Tamper with 1 bit in ciphertext/MAC-I payload
    bad_dl_pdu = valid_dl_pdu[:-1] + bytes([valid_dl_pdu[-1] ^ 0x01])
    ue_g7.handle_incoming_message({"msg_type": "DL_DCCH_MESSAGE", "c_rnti": 0x0092, "pdcp_pdu": bad_dl_pdu.hex()})

    # UE must drop silently, log WARNING, not send Failure, and retain as_security_active=True (catches G7)
    assert len(fake_air_g7) == 0, "UE must not send SecurityModeFailure on DL MAC-I failure outside SMC (catches G7)"
    assert ue_g7.as_security_active is True, "UE must retain as_security_active=True on DL MAC-I failure outside SMC"
    assert len(mock_nas_g7.dl) == 0, "Corrupted DL message must not reach NAS"

    # Subsequent valid DLInformationTransfer reaches NAS
    valid_dl_pdu2 = gnb_pdcp_g7.send(encode_dl_information_transfer(dedicated_nas_bytes=b"\x7e\x00\x55\xbb"))
    ue_g7.handle_incoming_message({"msg_type": "DL_DCCH_MESSAGE", "c_rnti": 0x0092, "pdcp_pdu": valid_dl_pdu2.hex()})
    assert len(mock_nas_g7.dl) == 1, "Subsequent valid DL message must still reach NAS"
    assert mock_nas_g7.dl[0] == b"\x7e\x00\x55\xbb"

    # 8. H1: ICS nr_enc=0x8000 with require_ciphering=True -> gNB sends no DL, as_ciph_algo is None (catches H1)
    sent_h1 = []
    class MockAirH1:
        def __init__(self):
            self.sock = object()
        def send(self, m):
            sent_h1.append(m)
    gnb_h1 = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1, air_client=MockAirH1(), require_ciphering=True)
    gnb_h1.ue_contexts[0x0095] = {
        "c_rnti": 0x0095,
        "ue_id": "ue_h1",
        "srb1_pdcp": PdcpEntity(rb_id=1, is_srb=True, entity_side="gnb"),
    }
    ics_h1 = encode_initial_context_setup_request(
        amf_ue_ngap_id=1, ran_ue_ngap_id=1, k_gnb=k_gnb_test5,
        mcc="001", mnc="01", region_id=1, set_id=1, pointer=0, sst=1,
        nr_enc=0x8000, nr_int=0x4000,
    )
    gnb_h1.handle_initial_context_setup_request(0x0095, decode_ngap_pdu(ics_h1))
    assert len(sent_h1) == 0, "gNB must not send any DL when no common ciphering algorithm supported (catches H1)"
    assert gnb_h1.ue_contexts[0x0095].get("as_ciph_algo") is None, "gNB must not select as_ciph_algo (catches H1)"
    assert gnb_h1.ue_contexts[0x0095].get("smc_pending") is not True

    # 9. H2: ICS nr_enc=0x4000, nr_int=0x2000 -> gNB sends no SMC, as_integ_algo is None (catches H2)
    sent_h2 = []
    class MockAirH2:
        def __init__(self):
            self.sock = object()
        def send(self, m):
            sent_h2.append(m)
    gnb_h2 = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1, air_client=MockAirH2(), require_ciphering=True)
    gnb_h2.ue_contexts[0x0096] = {
        "c_rnti": 0x0096,
        "ue_id": "ue_h2",
        "srb1_pdcp": PdcpEntity(rb_id=1, is_srb=True, entity_side="gnb"),
    }
    ics_h2 = encode_initial_context_setup_request(
        amf_ue_ngap_id=1, ran_ue_ngap_id=1, k_gnb=k_gnb_test5,
        mcc="001", mnc="01", region_id=1, set_id=1, pointer=0, sst=1,
        nr_enc=0x4000, nr_int=0x2000,
    )
    gnb_h2.handle_initial_context_setup_request(0x0096, decode_ngap_pdu(ics_h2))
    assert len(sent_h2) == 0, "gNB must not send SMC when UE only supports NIA3 (catches H2)"
    assert gnb_h2.ue_contexts[0x0096].get("as_integ_algo") is None, "gNB must not select as_integ_algo (catches H2)"
    assert gnb_h2.ue_contexts[0x0096].get("smc_pending") is not True

    # 10. H7: ICS nr_enc=0x4000, nr_int=0x8000 -> gNB sends no SMC, as_integ_algo is None (catches H7)
    sent_h7 = []
    class MockAirH7:
        def __init__(self):
            self.sock = object()
        def send(self, m):
            sent_h7.append(m)
    gnb_h7 = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1, air_client=MockAirH7(), require_ciphering=True)
    gnb_h7.ue_contexts[0x0097] = {
        "c_rnti": 0x0097,
        "ue_id": "ue_h7",
        "srb1_pdcp": PdcpEntity(rb_id=1, is_srb=True, entity_side="gnb"),
    }
    ics_h7 = encode_initial_context_setup_request(
        amf_ue_ngap_id=1, ran_ue_ngap_id=1, k_gnb=k_gnb_test5,
        mcc="001", mnc="01", region_id=1, set_id=1, pointer=0, sst=1,
        nr_enc=0x4000, nr_int=0x8000,
    )
    gnb_h7.handle_initial_context_setup_request(0x0097, decode_ngap_pdu(ics_h7))
    assert len(sent_h7) == 0, "gNB must not send SMC when UE only supports NIA1 (catches H7)"
    assert gnb_h7.ue_contexts[0x0097].get("as_integ_algo") is None, "gNB must not select as_integ_algo (catches H7)"
    assert gnb_h7.ue_contexts[0x0097].get("smc_pending") is not True

    # 11. H3: UE receives SMC nea1/nia2 with VALID MAC-I -> rejects nea1, sends Failure MAC-I 00000000, as_security_active False (catches H3)
    gnb_pdcp_h3 = PdcpEntity(rb_id=1, is_srb=True, entity_side="gnb")
    gnb_pdcp_h3.set_security(
        key_int=k_rrc_int_test5,
        key_enc=k_rrc_enc_test5,
        enable_integrity=True,
        enable_ciphering=False,
    )
    smc_nea1_rrc = encode_rrc_security_mode_command(
        tx_id=1,
        ciphering_algorithm="nea1",
        integrity_algorithm="nia2",
    )
    valid_nea1_smc_pdu = gnb_pdcp_h3.send(smc_nea1_rrc)

    sent_h3 = []
    class MockAirH3:
        def __init__(self):
            self.sock = object()
        def send(self, m):
            sent_h3.append(m)

    ue_h3 = UeRrcConnController(ue_id="ue_h3", clock=clock, pci=1, air_client=MockAirH3(), require_ciphering=True)
    ue_h3.c_rnti = 0x0098
    ue_h3.state = STATE_RRC_CONNECTED
    ue_h3.srb1_pdcp = PdcpEntity(rb_id=1, is_srb=True, entity_side="ue")
    ue_h3.nas = MockNas(k_amf=k_amf)

    ue_h3.handle_incoming_message({
        "msg_type": "DL_DCCH_MESSAGE",
        "c_rnti": 0x0098,
        "pdcp_pdu": valid_nea1_smc_pdu.hex(),
    })

    assert ue_h3.as_security_active is not True, "UE must not activate AS security for nea1 (catches H3)"
    assert ue_h3.as_security_failed is True
    assert len(sent_h3) == 1, "UE must send SecurityModeFailure for unsupported nea1 (catches H3)"
    fail_h3_pdu = unhexlify(sent_h3[0]["pdcp_pdu"])
    assert fail_h3_pdu[-4:] == b"\x00\x00\x00\x00", "SecurityModeFailure must be sent unprotected (MAC-I=0)"
    dec_fail_h3 = decode_rrc_security_mode_failure(fail_h3_pdu[2:-4])
    assert dec_fail_h3.get("message_type") == "securityModeFailure"
    assert dec_fail_h3.get("tx_id") == 1

    # 12. G11: SMC tx_id=2 with invalid MAC-I -> UE sends SecurityModeFailure with tx_id=2 (catches G11)
    gnb_pdcp_g11 = PdcpEntity(rb_id=1, is_srb=True, entity_side="gnb")
    gnb_pdcp_g11.set_security(
        key_int=k_rrc_int_test5,
        enable_integrity=True,
        enable_ciphering=False,
    )
    smc_tx2_rrc = encode_rrc_security_mode_command(
        tx_id=2,
        ciphering_algorithm="nea2",
        integrity_algorithm="nia2",
    )
    smc_tx2_pdu = gnb_pdcp_g11.send(smc_tx2_rrc)
    corrupt_smc_tx2_pdu = smc_tx2_pdu[:-1] + bytes([smc_tx2_pdu[-1] ^ 0x01])

    sent_g11 = []
    class MockAirG11:
        def __init__(self):
            self.sock = object()
        def send(self, m):
            sent_g11.append(m)

    ue_g11 = UeRrcConnController(ue_id="ue_g11", clock=clock, pci=1, air_client=MockAirG11(), require_ciphering=True)
    ue_g11.c_rnti = 0x0099
    ue_g11.state = STATE_RRC_CONNECTED
    ue_g11.srb1_pdcp = PdcpEntity(rb_id=1, is_srb=True, entity_side="ue")
    ue_g11.nas = MockNas(k_amf=k_amf)

    ue_g11.handle_incoming_message({
        "msg_type": "DL_DCCH_MESSAGE",
        "c_rnti": 0x0099,
        "pdcp_pdu": corrupt_smc_tx2_pdu.hex(),
    })

    assert ue_g11.as_security_failed is True
    assert len(sent_g11) == 1, "UE must send SecurityModeFailure when MAC-I fails"
    fail_g11_pdu = unhexlify(sent_g11[0]["pdcp_pdu"])
    assert fail_g11_pdu[-4:] == b"\x00\x00\x00\x00"
    dec_fail_g11 = decode_rrc_security_mode_failure(fail_g11_pdu[2:-4])
    assert dec_fail_g11.get("message_type") == "securityModeFailure"
    assert dec_fail_g11.get("tx_id") == 2, "Failure must carry tx_id=2 matching SMC (catches G11)"

    # 13. 5.3: ValueError when configuring algorithms not implemented in PDCP
    with pytest.raises(ValueError, match="ciphering"):
        GnbRrcConnController(ciph_algos=("nea1",))
    with pytest.raises(ValueError, match="integrity"):
        GnbRrcConnController(integ_algos=("nia0",))

    # 14. 5.1 Review 34: default priority chooses nea2 over nea0 when require_ciphering=False (catches I7)
    sent_i7 = []
    class MockAirI7:
        def __init__(self):
            self.sock = object()
        def send(self, m):
            sent_i7.append(m)
    gnb_i7 = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1, air_client=MockAirI7(), require_ciphering=False)
    c_rnti_i7 = 0x00A1
    gnb_i7.ue_contexts[c_rnti_i7] = {
        "c_rnti": c_rnti_i7,
        "ue_id": "ue_i7",
        "srb1_pdcp": PdcpEntity(rb_id=1, is_srb=True, entity_side="gnb"),
        "state": "RRC_CONNECTED",
    }
    ics_i7 = encode_initial_context_setup_request(
        amf_ue_ngap_id=1, ran_ue_ngap_id=1, k_gnb=k_gnb_test5,
        mcc="001", mnc="01", region_id=1, set_id=1, pointer=0, sst=1,
        nr_enc=0x4000, nr_int=0x4000,
    )
    gnb_i7.handle_initial_context_setup_request(c_rnti_i7, decode_ngap_pdu(ics_i7))
    assert len(sent_i7) == 1, "gNB must send SMC"
    smc_i7_raw = unhexlify(sent_i7[0]["pdcp_pdu"])
    dec_smc_i7 = decode_rrc_security_mode_command(smc_i7_raw[2:-4])
    assert dec_smc_i7.get("ciphering_algorithm") == "nea2", "SMC PDU must select nea2 when require_ciphering=False and UE supports NEA2 (catches I7)"

    # 15. 5.1 Review 34: ciph_algos parameter is respected; when ciph_algos=("nea2",), require_ciphering=False, and ICS nr_enc=0x0000, no DL is sent (catches I5)
    sent_i5 = []
    class MockAirI5:
        def __init__(self):
            self.sock = object()
        def send(self, m):
            sent_i5.append(m)
    gnb_i5 = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1, air_client=MockAirI5(), require_ciphering=False, ciph_algos=("nea2",))
    gnb_i5.ue_contexts[0x00A2] = {
        "c_rnti": 0x00A2,
        "ue_id": "ue_i5",
        "srb1_pdcp": PdcpEntity(rb_id=1, is_srb=True, entity_side="gnb"),
        "state": "RRC_CONNECTED",
    }
    ics_i5 = encode_initial_context_setup_request(
        amf_ue_ngap_id=1, ran_ue_ngap_id=1, k_gnb=k_gnb_test5,
        mcc="001", mnc="01", region_id=1, set_id=1, pointer=0, sst=1,
        nr_enc=0x0000, nr_int=0x4000,
    )
    gnb_i5.handle_initial_context_setup_request(0x00A2, decode_ngap_pdu(ics_i5))
    assert len(sent_i5) == 0, "gNB must not send any DL over MockAir when ciph_algos=('nea2',) and UE only has NEA0 capability (catches I5)"

    # 16. 5.1 Review 34: every element of ciph_algos and integ_algos is checked (catches I8)
    with pytest.raises(ValueError, match="ciphering"):
        GnbRrcConnController(ciph_algos=("nea2", "nea1"))
    with pytest.raises(ValueError, match="integrity"):
        GnbRrcConnController(integ_algos=("nia2", "nia3"))

    # 17. 5.2 Review 34: rejection of configurations that can never activate AS security
    # (a) string passed instead of sequence -> TypeError
    with pytest.raises(TypeError, match="integ_algos"):
        GnbRrcConnController(integ_algos="nia2")
    with pytest.raises(TypeError, match="ciph_algos"):
        GnbRrcConnController(ciph_algos="nea2")

    # (b) empty integ_algos -> ValueError
    with pytest.raises(ValueError, match="integ_algos"):
        GnbRrcConnController(integ_algos=())

    # (c) empty ciph_algos -> ValueError
    with pytest.raises(ValueError, match="ciph_algos"):
        GnbRrcConnController(ciph_algos=())

    # (d) require_ciphering=True with only nea0 -> ValueError
    with pytest.raises(ValueError, match="require_ciphering"):
        GnbRrcConnController(require_ciphering=True, ciph_algos=("nea0",))

    # (e) Valid case: require_ciphering=False with ciph_algos=("nea0",) initializes successfully
    gnb_valid_nea0 = GnbRrcConnController(require_ciphering=False, ciph_algos=("nea0",))
    assert gnb_valid_nea0.configured_ciph_algos == ["nea0"]

    # 18. Review 35 ?5.1: normalization and validation of algorithm sequences
    with pytest.raises(TypeError, match="set or frozenset"):
        GnbRrcConnController(ciph_algos={"nea2", "nea0"})
    with pytest.raises(TypeError, match="set or frozenset"):
        GnbRrcConnController(integ_algos={"nia2"})
    with pytest.raises(TypeError, match="elements must be str"):
        GnbRrcConnController(ciph_algos=b"nea2")
    with pytest.raises(TypeError, match="elements must be str"):
        GnbRrcConnController(ciph_algos=("nea2", None))
    # generator is consumed into tuple once and configured successfully
    gnb_gen = GnbRrcConnController(ciph_algos=(a for a in ("nea2", "nea0")), integ_algos=(a for a in ("nia2",)))
    assert gnb_gen.configured_ciph_algos == ["nea2", "nea0"]
    assert gnb_gen.configured_integ_algos == ["nia2"]


# ---------------------------------------------------------------------------
# Test 6: Post-SMC DL ciphering (F1), ICS NAS-PDU retention (F11), and non-zero UL COUNT K_gNB derivation (F15)
# ---------------------------------------------------------------------------
def test_6_as_security_post_smc_ciphering_ics_nas_pdu_and_nonzero_nas_count():
    """Test 6: Post-SMC DL ciphering (F1), ICS NAS-PDU retention (F11), and non-zero UL COUNT K_gNB derivation (F15)."""
    clock = LocalClock()
    clock.on_tick(0)

    # 1. Post-SMC DL DCCH is ciphered and successfully deciphered by UE (catches F1)
    k_amf = bytes(range(32))
    k_gnb = derive_k_gnb(k_amf=k_amf, count=0, access_type=1)

    sent_gnb_air = []
    sent_ue_air = []

    class MockAirClient:
        def __init__(self, target_list):
            self.sock = object()
            self.target_list = target_list
        def send(self, m):
            self.target_list.append(m)

    gnb = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1, air_client=MockAirClient(sent_gnb_air), require_ciphering=True)
    c_rnti = 0x0077
    gnb_pdcp = PdcpEntity(rb_id=1, is_srb=True, entity_side="gnb")
    gnb.ue_contexts[c_rnti] = {
        "c_rnti": c_rnti,
        "ue_id": "ue_f1",
        "srb1_pdcp": gnb_pdcp,
        "state": "RRC_CONNECTED",
    }

    ue = UeRrcConnController(ue_id="ue_f1", clock=clock, pci=1, air_client=MockAirClient(sent_ue_air), require_ciphering=True)
    ue.c_rnti = c_rnti
    ue.state = STATE_RRC_CONNECTED
    ue_pdcp = PdcpEntity(rb_id=1, is_srb=True, entity_side="ue")
    ue.srb1_pdcp = ue_pdcp
    mock_nas = MockNas(k_amf=k_amf)
    ue.nas = mock_nas

    # ICS triggers gNB to send SMC
    test_ics_nas_pdu = b"\x7e\x00\x41\xaa\xbb\xcc"
    ics_pdu = encode_initial_context_setup_request(
        amf_ue_ngap_id=1,
        ran_ue_ngap_id=1,
        k_gnb=k_gnb,
        mcc="001",
        mnc="01",
        region_id=1,
        set_id=1,
        pointer=0,
        sst=1,
        nr_enc=0x4000,
        nr_int=0x4000,
        nas_pdu=test_ics_nas_pdu,
    )
    gnb.handle_initial_context_setup_request(c_rnti, decode_ngap_pdu(ics_pdu))

    # Verify gNB retained NAS-PDU from InitialContextSetupRequest (catches F11)
    assert gnb.ue_contexts[c_rnti].get("nas_pdu") == test_ics_nas_pdu, "gNB must retain nas_pdu from ICS (catches F11)"

    # Deliver SMC to UE
    assert len(sent_gnb_air) == 1
    ue.handle_incoming_message({"msg_type": "DL_DCCH_MESSAGE", "c_rnti": c_rnti, "pdcp_pdu": sent_gnb_air[-1]["pdcp_pdu"]})
    assert ue.as_security_active is True
    assert ue.srb1_pdcp.ciphering_enabled is True, "UE must enable ciphering after Complete (catches F12)"

    # Deliver SecurityModeComplete to gNB
    assert len(sent_ue_air) == 1
    gnb.handle_ul_dcch({"c_rnti": c_rnti, "ue_id": "ue_f1", "pdcp_pdu": sent_ue_air[-1]["pdcp_pdu"]})
    assert gnb.ue_contexts[c_rnti].get("as_security_active") is True

    # gNB sends post-SMC DLInformationTransfer (must be ciphered with tx_ciphering_enabled=True)
    sent_gnb_air.clear()
    test_nas_dl = b"\x7e\x00\x56\x00\x12\x34"
    gnb.send_dl_information_transfer(c_rnti, test_nas_dl)
    assert len(sent_gnb_air) == 1
    dl_pdcp_wire = unhexlify(sent_gnb_air[-1]["pdcp_pdu"])
    # If gNB did not cipher (F1 mutated tx_ciphering_enabled=True to pass), the plain NAS bytes would be visible on the wire
    assert test_nas_dl not in dl_pdcp_wire, "DL DCCH post-SMC must be ciphered on wire (catches F1)"

    # Deliver to UE: UE's rx_ciphering_enabled must decipher correctly
    mock_nas.dl.clear()
    ue.handle_incoming_message({"msg_type": "DL_DCCH_MESSAGE", "c_rnti": c_rnti, "pdcp_pdu": sent_gnb_air[-1]["pdcp_pdu"]})
    assert len(mock_nas.dl) == 1, "UE must decipher post-SMC DL DCCH (catches F1)"
    assert mock_nas.dl[0] == test_nas_dl

    # 2. Non-zero UL COUNT in NAS SecurityModeComplete drives K_gNB derivation (catches F15)
    async def _async_f15():
        amf_auth = AmfAuthController(clock=clock)
        ue_ctx = AmfUeContext(supi="imsi-001010000000001", amf_ue_ngap_id=1, ran_ue_ngap_id=1)
        ue_ctx.k_amf = k_amf
        # Pending NAS security context with non-zero initial UL count (e.g. 5)
        nas_sec = NasSecurityContext(
            k_amf=k_amf,
            ciph_algo=2,
            integ_algo=2,
            ngksi=1,
        )
        nas_sec.ul_sqn = 5
        ue_ctx.pending_nas_sec_ctx = nas_sec
        ue_ctx.security_capabilities = {"5G-EA2_128": True, "5G-IA2_128": True}

        # Build and protect SecurityModeComplete using this context
        smcp_plain = build_security_mode_complete(imeisv="1234567890123456")
        smcp_wire = nas_sec.protect_nas_pdu(
            plain_pdu=smcp_plain,
            sec_hdr_type=SEC_HDR_INTEGRITY_CIPHERED_NEW_CTX,
            direction=NAS_DIR_UPLINK,
        )
        assert await amf_auth.handle_security_mode_complete(ue_ctx, smcp_wire) is True
        # Verify that AMF recorded the non-zero rx_count (5)
        assert ue_ctx.last_rx_ul_count == 5, "AMF must store rx_count from SecurityModeComplete (catches F15)"

        # AMF derives K_gNB using last_rx_ul_count
        amf_server = AmfN2Server(ip="127.0.0.1", port=0)
        amf_server.ue_contexts[1] = ue_ctx
        await amf_server.send_initial_context_setup_request(1)
        assert ue_ctx.k_gnb == derive_k_gnb(k_amf=k_amf, count=5, access_type=1), "AMF must derive K_gNB using last_rx_ul_count=5 (catches F15)"

    asyncio.run(_async_f15())

    # 3. Real UeNas sending 2 protected UL messages after SMC Complete drives K_gNB matching (catches G8)
    async def _async_g8():
        usim = Usim(supi="imsi-001010000000001", subscribers_path="data/subscribers.yaml")
        sent_nas_pdus = []
        ue_nas = UeNas(usim=usim, clock=clock, ue_id=1, pci=1, send_ul_nas=lambda p: sent_nas_pdus.append(p))
        k_amf_g8 = bytes(range(32))
        ue_nas.k_amf = k_amf_g8
        ue_nas.nas_security_active = True
        ue_nas.nas_sec_ctx = NasSecurityContext(k_amf=k_amf_g8, ciph_algo=2, integ_algo=2, ngksi=1)

        # 1. NAS SMC Complete sent by UE
        smcp = build_security_mode_complete(imeisv="1234567890123456")
        ue_nas.send_protected_ul_nas(smcp, sec_hdr_type=SEC_HDR_INTEGRITY_CIPHERED_NEW_CTX)
        assert ue_nas.last_tx_ul_count == 0

        # AMF receives SMC Complete
        amf_auth = AmfAuthController(clock=clock)
        ue_ctx = AmfUeContext(supi="imsi-001010000000001", amf_ue_ngap_id=1, ran_ue_ngap_id=1)
        ue_ctx.k_amf = k_amf_g8
        ue_ctx.pending_nas_sec_ctx = NasSecurityContext(k_amf=k_amf_g8, ciph_algo=2, integ_algo=2, ngksi=1)
        ue_ctx.security_capabilities = {"5G-EA2_128": True, "5G-IA2_128": True}
        assert await amf_auth.handle_security_mode_complete(ue_ctx, sent_nas_pdus[-1]) is True
        assert ue_ctx.last_rx_ul_count == 0

        # 2. UE sends 2 more protected UL NAS messages
        msg1 = b"\x7e\x00\x61\x01\xaa"
        ue_nas.send_protected_ul_nas(msg1)
        amf_sec = ue_ctx.nas_sec_ctx
        dec1, sec_hdr1, rx_c1 = amf_sec.unprotect_nas_pdu(sent_nas_pdus[-1], NAS_DIR_UPLINK)
        ue_ctx.last_rx_ul_count = rx_c1

        msg2 = b"\x7e\x00\x61\x02\xbb"
        ue_nas.send_protected_ul_nas(msg2)
        dec2, sec_hdr2, rx_c2 = amf_sec.unprotect_nas_pdu(sent_nas_pdus[-1], NAS_DIR_UPLINK)
        ue_ctx.last_rx_ul_count = rx_c2

        # Both sides now have non-zero UL COUNT = 2
        assert ue_nas.last_tx_ul_count == 2, f"UE NAS last_tx_ul_count must be updated to 2 (catches G8)"
        assert ue_ctx.last_rx_ul_count == 2

        # 3. AMF generates InitialContextSetupRequest with K_gNB derived from COUNT=2
        amf_srv = AmfN2Server(ip="127.0.0.1", port=0)
        amf_srv.ue_contexts[1] = ue_ctx
        await amf_srv.send_initial_context_setup_request(1)
        expected_k_gnb = derive_k_gnb(k_amf=k_amf_g8, count=2, access_type=1)
        assert ue_ctx.k_gnb == expected_k_gnb

        # 4. gNB processes ICS and sends AS SMC to UE
        sent_g8_gnb = []
        sent_g8_ue = []
        gnb_g8 = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1, air_client=MockAirClient(sent_g8_gnb), require_ciphering=True)
        gnb_g8.ue_contexts[0x0099] = {
            "c_rnti": 0x0099,
            "ue_id": "ue_g8",
            "srb1_pdcp": PdcpEntity(rb_id=1, is_srb=True, entity_side="gnb"),
        }
        ics_wire = encode_initial_context_setup_request(
            amf_ue_ngap_id=1, ran_ue_ngap_id=1, k_gnb=ue_ctx.k_gnb,
            mcc="001", mnc="01", region_id=1, set_id=1, pointer=0, sst=1,
            nr_enc=0x4000, nr_int=0x4000,
        )
        gnb_g8.handle_initial_context_setup_request(0x0099, decode_ngap_pdu(ics_wire))
        assert len(sent_g8_gnb) == 1

        # 5. UE receives AS SMC
        ue_rrc_g8 = UeRrcConnController(ue_id="ue_g8", clock=clock, pci=1, air_client=MockAirClient(sent_g8_ue), require_ciphering=True)
        ue_rrc_g8.c_rnti = 0x0099
        ue_rrc_g8.state = STATE_RRC_CONNECTED
        ue_rrc_g8.srb1_pdcp = PdcpEntity(rb_id=1, is_srb=True, entity_side="ue")
        ue_rrc_g8.nas = ue_nas

        ue_rrc_g8.handle_incoming_message({"msg_type": "DL_DCCH_MESSAGE", "c_rnti": 0x0099, "pdcp_pdu": sent_g8_gnb[-1]["pdcp_pdu"]})

        assert ue_rrc_g8.as_security_active is True, "AS security must activate successfully (catches G8)"
        assert ue_rrc_g8.k_gnb == ue_ctx.k_gnb == expected_k_gnb, "UE K_gNB must match AMF K_gNB (catches G8)"
        assert len(sent_g8_ue) == 1
        r_comp = gnb_g8.handle_ul_dcch({"c_rnti": 0x0099, "ue_id": "ue_g8", "pdcp_pdu": sent_g8_ue[-1]["pdcp_pdu"]})
        assert r_comp is not None and r_comp.get("status") == "OK"
        assert gnb_g8.ue_contexts[0x0099]["as_security_active"] is True

    asyncio.run(_async_g8())



# ---------------------------------------------------------------------------
# Test 7: Integration over real AirProcess with SMC bit flip and unprotected UL NAS
# ---------------------------------------------------------------------------
def test_7_integration_smc_bit_flip_and_unprotected_ul_transfer():
    """Test 7: 1-bit flip in SMC over real AirProcess -> Failure (unprotected) -> unprotected UL to AMF."""
    async def _run():
        trace_events = []
        def on_trace(ev):
            trace_events.append(ev)

        clock = LocalClock()
        clock.on_tick(0)

        udm = UdmServer(host=UDM_DEFAULT_IP, port=UDM_DEFAULT_PORT, subscribers_path="data/subscribers.yaml", trace_callback=on_trace)
        await udm.start()

        ausf = AusfServer(host=AUSF_DEFAULT_IP, port=AUSF_DEFAULT_PORT, udm_url=f"http://{UDM_DEFAULT_IP}:{UDM_DEFAULT_PORT}", trace_callback=on_trace)
        await ausf.start()

        amf = AmfN2Server(ip=AMF_DEFAULT_IP, port=AMF_DEFAULT_PORT, clock=clock, ausf_url=f"http://{AUSF_DEFAULT_IP}:{AUSF_DEFAULT_PORT}", trace_callback=on_trace, auto_smc=True, auto_ics=True)
        await amf.start()

        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            air_port = s.getsockname()[1]
        air_proc = AirProcess(host="127.0.0.1", port=air_port, clock=clock)
        air_proc.start()

        gnb_n2 = GnbN2Client(gnb_id=1, local_ip="127.0.0.2", amf_ip=AMF_DEFAULT_IP, amf_port=AMF_DEFAULT_PORT, clock=clock, trace_callback=on_trace)
        gnb_air = AirClient(entity_id="gnb1", entity_type="gnb", air_port=air_port, pci=1, local_clock=clock)
        ue_air = AirClient(entity_id="ue_1", entity_type="ue", air_port=air_port, pci=1, local_clock=clock)

        try:
            assert await gnb_n2.setup() is True
            gnb_air.connect()
            gnb_rrc = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1, trace_callback=on_trace, n2_client=gnb_n2, air_client=gnb_air, require_ciphering=True)

            # Hook gNB _send_over_air to tamper with SMC by flipping 1 bit in MAC-I field
            orig_send = gnb_rrc._send_over_air
            smc_tampered = [False]

            def hooked_send(m):
                if m.get("channel") == "nr-rrc.dl.dcch" and not smc_tampered[0]:
                    raw = unhexlify(m["pdcp_pdu"])
                    if len(raw) >= 6:
                        try:
                            dec = decode_rrc_security_mode_command(raw[2:-4])
                            if dec.get("message_type") == "securityModeCommand":
                                tampered = raw[:-1] + bytes([raw[-1] ^ 0x01])
                                m = dict(m, pdcp_pdu=tampered.hex())
                                smc_tampered[0] = True
                        except Exception:
                            pass
                orig_send(m)

            gnb_rrc._send_over_air = hooked_send

            usim = Usim(supi="imsi-001010000000001", subscribers_path="data/subscribers.yaml")
            ue_air.connect()
            ue_rrc = UeRrcConnController(ue_id="1", clock=clock, pci=1, usim=usim, air_client=ue_air, trace_callback=on_trace, require_ciphering=True)

            ue_rrc.start_connection()

            # Wait until UE experiences AS security failure and gNB detects Failure
            async def _wait_failure():
                while True:
                    if (
                        ue_rrc.as_security_failed
                        and gnb_rrc.ue_contexts
                    ):
                        c_rnti = ue_rrc.c_rnti
                        if c_rnti and c_rnti in gnb_rrc.ue_contexts:
                            ctx = gnb_rrc.ue_contexts[c_rnti]
                            if ctx.get("as_security_failed"):
                                return ctx
                    await asyncio.sleep(0.02)

            gnb_ctx = await asyncio.wait_for(_wait_failure(), timeout=6.0)

            assert smc_tampered[0] is True, "SMC must have been tampered"
            assert ue_rrc.as_security_failed is True
            assert ue_rrc.as_security_active is False
            assert gnb_ctx.get("as_security_failed") is True
            assert gnb_ctx["srb1_pdcp"].integrity_enabled is False, "gNB must revert SRB1 integrity to disabled"

            # Now UE sends unprotected ULInformationTransfer over AirProcess
            sample_nas_ul = b"\x7e\x00\x45\x11\x22\x33"
            ue_rrc.send_ul_information_transfer(sample_nas_ul)

            # Wait for gNB to receive and forward to AMF via UplinkNASTransport
            async def _wait_amf_uplink():
                while True:
                    for e in trace_events:
                        if e.get("proto") == "ngap" and "UplinkNASTransport" in e.get("name", ""):
                            if sample_nas_ul.hex() in (e.get("plain_hex") or "") or sample_nas_ul.hex() in (e.get("raw_hex") or ""):
                                return True
                    await asyncio.sleep(0.02)

            await asyncio.wait_for(_wait_amf_uplink(), timeout=3.0)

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
# Test 8: Integration over real AirProcess with auto_ics=False and DL NAS before ICS
# ---------------------------------------------------------------------------
def test_8_integration_dl_nas_before_ics_auto_ics_false():
    """Test 8: AMF auto_ics=False transmits DL NAS before ICS over AirProcess -> NAS receives -> ICS activates AS."""
    async def _run():
        trace_events = []
        def on_trace(ev):
            trace_events.append(ev)

        clock = LocalClock()
        clock.on_tick(0)

        udm = UdmServer(host=UDM_DEFAULT_IP, port=UDM_DEFAULT_PORT, subscribers_path="data/subscribers.yaml", trace_callback=on_trace)
        await udm.start()

        ausf = AusfServer(host=AUSF_DEFAULT_IP, port=AUSF_DEFAULT_PORT, udm_url=f"http://{UDM_DEFAULT_IP}:{UDM_DEFAULT_PORT}", trace_callback=on_trace)
        await ausf.start()

        # auto_ics=False: AMF completes NAS SMC but does NOT automatically send ICS
        amf = AmfN2Server(ip=AMF_DEFAULT_IP, port=AMF_DEFAULT_PORT, clock=clock, ausf_url=f"http://{AUSF_DEFAULT_IP}:{AUSF_DEFAULT_PORT}", trace_callback=on_trace, auto_smc=True, auto_ics=False)
        await amf.start()

        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            air_port = s.getsockname()[1]
        air_proc = AirProcess(host="127.0.0.1", port=air_port, clock=clock)
        air_proc.start()

        gnb_n2 = GnbN2Client(gnb_id=1, local_ip="127.0.0.2", amf_ip=AMF_DEFAULT_IP, amf_port=AMF_DEFAULT_PORT, clock=clock, trace_callback=on_trace)
        gnb_air = AirClient(entity_id="gnb1", entity_type="gnb", air_port=air_port, pci=1, local_clock=clock)
        ue_air = AirClient(entity_id="ue_1", entity_type="ue", air_port=air_port, pci=1, local_clock=clock)

        try:
            assert await gnb_n2.setup() is True
            gnb_air.connect()
            gnb_rrc = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1, trace_callback=on_trace, n2_client=gnb_n2, air_client=gnb_air, require_ciphering=True)

            usim = Usim(supi="imsi-001010000000001", subscribers_path="data/subscribers.yaml")
            ue_air.connect()
            ue_rrc = UeRrcConnController(ue_id="1", clock=clock, pci=1, usim=usim, air_client=ue_air, trace_callback=on_trace, require_ciphering=True)

            ue_rrc.start_connection()

            # 1. Wait until NAS SMC Complete is processed at AMF (UE has K_AMF, but AS security not active)
            async def _wait_nas_smc():
                while True:
                    if amf.ue_contexts:
                        ctx = list(amf.ue_contexts.values())[0]
                        if ctx.nas_sec_ctx is not None:
                            return ctx
                    await asyncio.sleep(0.02)

            amf_ctx = await asyncio.wait_for(_wait_nas_smc(), timeout=5.0)

            # Allow time for any pending messages to settle
            await asyncio.sleep(0.1)

            # Invariant: AS security is NOT active yet
            assert ue_rrc.as_security_active is not True
            assert ue_rrc.srb1_pdcp.integrity_enabled is False

            # 2. AMF transmits DL NAS message before ICS (protected under NAS security context)
            sample_dl_nas = b"\x7e\x00\x5b\x01"  # Identity Request
            protected_dl_nas = amf_ctx.nas_sec_ctx.protect_nas_pdu(
                plain_pdu=sample_dl_nas,
                sec_hdr_type=SEC_HDR_INTEGRITY_CIPHERED,
                direction=NAS_DIR_DOWNLINK,
            )
            await amf.send_downlink_nas_transport(amf_ue_ngap_id=amf_ctx.amf_ue_ngap_id, nas_pdu=protected_dl_nas, gnb_id=1)

            # 3. Wait for UE to receive DLInformationTransfer over AirProcess and deliver plaintext to NAS (catches H9)
            async def _wait_dl_nas_received():
                while True:
                    if ue_rrc.nas and sample_dl_nas in getattr(ue_rrc.nas, "dl_nas_received", []):
                        return True
                    await asyncio.sleep(0.02)

            await asyncio.wait_for(_wait_dl_nas_received(), timeout=3.0)

            # AS security still NOT active and no failure triggered
            assert ue_rrc.as_security_active is not True
            assert ue_rrc.as_security_failed is False
            assert ue_rrc.srb1_pdcp.integrity_enabled is False

            # 4. Now AMF explicitly triggers InitialContextSetupRequest
            await amf.send_initial_context_setup_request(amf_ctx.amf_ue_ngap_id)

            # 5. Wait for AS security activation
            async def _wait_as_sec():
                while True:
                    if ue_rrc.as_security_active and gnb_rrc.ue_contexts:
                        c_rnti = ue_rrc.c_rnti
                        if c_rnti and c_rnti in gnb_rrc.ue_contexts:
                            if gnb_rrc.ue_contexts[c_rnti].get("as_security_active"):
                                return True
                    await asyncio.sleep(0.02)

            await asyncio.wait_for(_wait_as_sec(), timeout=5.0)
            assert ue_rrc.as_security_active is True
            assert gnb_rrc.ue_contexts[ue_rrc.c_rnti]["as_security_active"] is True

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


def test_pdcp_entity_thread_safety_lock():
    """Review 36 §5.1: Verify PdcpEntity has thread lock and safe concurrent send/receive."""
    import threading
    from emu5g.protocols.pdcp import PdcpEntity

    pdcp = PdcpEntity(rb_id=1, is_srb=True, entity_side="gnb")
    assert hasattr(pdcp, "_lock")
    assert isinstance(pdcp._lock, type(threading.RLock()))

    # Concurrent sends do not corrupt COUNT or state
    errors = []

    def _worker():
        try:
            for _ in range(50):
                pdcp.send(b"hello world")
        except Exception as e:
            errors.append(e)

    threads = [threading.Thread(target=_worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert not errors, f"Concurrent PDCP sends failed: {errors}"
    assert pdcp.current_tx_count == 200

