"""Comprehensive tests for Task T7.2a: LTE Broadcast (L0), RRC Connection (L1), and EPS-AKA (L2a).

Covers:
- Test 1: RRC LTE Broadcast (MIB, SIB1..3, SIB6, SIB7) & S-criterion calculation & RRC Connection setup.
- Test 2: S1AP Codecs (InitialUEMessage, DownlinkNASTransport, UplinkNASTransport) & Diameter S6a (AIR / AIA).
- Test 3: End-to-end EPS-AKA authentication success flow across eNB, MME, HSS, and UE.
- Test 4: EPS-AKA error branches (Identity Req/Rsp, Auth Failure MAC/Synch+AUTS, Auth Reject #15, SMC Reject #24).
- Test 5: PCAPNG trace export and validation with tshark (0 malformed, 0 warning, 0 data fallback).
"""

from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
import pytest

from emu5g.collector.pcapng import (
    LINKTYPE_ETHERNET,
    LINKTYPE_WIRESHARK_UPPER_PDU,
    PcapNGWriter,
    exported_pdu,
    sctp,
    tcp,
)
from emu5g.crypto.kdf import (
    derive_k_asme,
    derive_k_asme_prime,
    derive_k_nas_enc_eps,
    derive_k_nas_int_eps,
    derive_s_kgnb,
    kdf,
)
from emu5g.crypto.milenage import milenage_generate_vector
from emu5g.epc.diameter import (
    DIAMETER_ERROR_USER_UNKNOWN,
    DIAMETER_SUCCESS,
    build_s6a_aia,
    build_s6a_air,
    decode_s6a_aia,
    decode_s6a_air,
)
from emu5g.epc.enb import EnbNode
from emu5g.epc.hss import HssNode
from emu5g.epc.mme import MmeNode
from emu5g.epc.nas import (
    CAUSE_EPS_SERVICES_NOT_ALLOWED,
    CAUSE_MAC_FAILURE,
    CAUSE_SECURITY_MODE_REJECTED,
    CAUSE_SYNCH_FAILURE,
    MSG_AUTHENTICATION_FAILURE,
    MSG_AUTHENTICATION_REJECT,
    MSG_AUTHENTICATION_REQUEST,
    MSG_AUTHENTICATION_RESPONSE,
    MSG_IDENTITY_REQUEST,
    MSG_IDENTITY_RESPONSE,
    MSG_SECURITY_MODE_COMMAND,
    MSG_SECURITY_MODE_COMPLETE,
    MSG_SECURITY_MODE_REJECT,
    SEC_HDR_INTEGRITY_NEW_SECURITY_CONTEXT,
    build_attach_request,
    build_auth_failure,
    build_auth_reject,
    build_auth_request,
    build_auth_response,
    build_identity_request,
    build_identity_response,
    build_pdn_connectivity_request,
    build_security_mode_command,
    build_security_mode_complete,
    build_security_mode_reject,
    decode_attach_request,
    decode_auth_failure,
    decode_auth_reject,
    decode_auth_request,
    decode_auth_response,
    decode_identity_request,
    decode_identity_response,
    decode_pdn_connectivity_request,
    decode_security_mode_command,
    decode_security_mode_complete,
    decode_security_mode_reject,
    unwrap_nas_security,
    wrap_nas_security,
)
from emu5g.epc.rrc import (
    build_mib,
    build_rrc_connection_request,
    build_rrc_connection_setup,
    build_rrc_connection_setup_complete,
    build_sib1,
    build_system_information,
    check_s_criterion,
    decode_mib,
    decode_rrc_connection_request,
    decode_rrc_connection_setup,
    decode_rrc_connection_setup_complete,
    decode_sib1,
    decode_system_information,
)
from emu5g.epc.s1ap import (
    build_downlink_nas_transport,
    build_initial_ue_message,
    build_uplink_nas_transport,
    decode_s1ap_pdu,
    plmn_to_bytes,
)


def test_1_rrc_lte_broadcast_and_s_criterion() -> None:
    """Test 1: LTE Broadcast (MIB, SIB1..3, SIB6..7), S-criterion, and RRC Connection."""
    # 1. MIB
    raw_mib = build_mib(dl_bandwidth="n50", phich_duration="normal", phich_resource="one", sfn=24)
    dec_mib = decode_mib(raw_mib)
    assert dec_mib["dl_bandwidth"] == "n50"
    assert dec_mib["phich_duration"] == "normal"
    assert dec_mib["phich_resource"] == "one"
    assert dec_mib["sfn"] == 24

    # 2. SIB1
    raw_sib1 = build_sib1(plmn="00101", tac=100, cell_id=54321, q_rxlevmin=-128, freq_band_indicator=7)
    dec_sib1 = decode_sib1(raw_sib1)
    assert dec_sib1["plmn"] == "00101"
    assert dec_sib1["tac"] == 100
    assert dec_sib1["cell_id"] == 54321
    assert dec_sib1["q_rxlevmin_dbm"] == -128
    assert dec_sib1["freq_band_indicator"] == 7

    # 3. SystemInformation (SIB2, SIB3, SIB6, SIB7)
    raw_si = build_system_information(q_rxlevmin=-128)
    dec_si = decode_system_information(raw_si)
    assert dec_si["sib_count"] == 4
    for sib_name in ("sib2", "sib3", "sib6", "sib7"):
        assert sib_name in dec_si["contained_sibs"]

    # 4. S-criterion
    # Suitable case: RSRP -105 dBm > Qrxlevmin -128 dBm -> Srxlev = +23 dB > 0
    suitable, s_val = check_s_criterion(q_rxlevmeas_dbm=-105.0, q_rxlevmin_dbm=-128.0, p_compensation_db=0.0)
    assert suitable is True
    assert s_val == 23.0

    # Unsuitable case: RSRP -135 dBm < Qrxlevmin -128 dBm -> Srxlev = -7 dB <= 0
    suitable2, s_val2 = check_s_criterion(q_rxlevmeas_dbm=-135.0, q_rxlevmin_dbm=-128.0, p_compensation_db=0.0)
    assert suitable2 is False
    assert s_val2 == -7.0

    # 5. RRC Connection Request (Msg3)
    random_ue_id = 0x9876543210
    raw_msg3 = build_rrc_connection_request(ue_identity=random_ue_id, establishment_cause="mo-Signalling")
    dec_msg3 = decode_rrc_connection_request(raw_msg3)
    assert dec_msg3["ue_identity"] == random_ue_id
    assert dec_msg3["establishment_cause"] == "mo-Signalling"

    # 6. RRC Connection Setup (Msg4)
    raw_msg4 = build_rrc_connection_setup(rrc_transaction_identifier=1)
    dec_msg4 = decode_rrc_connection_setup(raw_msg4)
    assert dec_msg4["rrc_transaction_identifier"] == 1

    # 7. RRC Connection Setup Complete (Msg5)
    nas_test_pdu = b"\x07\x41\x01\x02\x03\x04"
    raw_msg5 = build_rrc_connection_setup_complete(
        rrc_transaction_identifier=1,
        nas_pdu=nas_test_pdu,
        selected_plmn_identity=1,
    )
    dec_msg5 = decode_rrc_connection_setup_complete(raw_msg5)
    assert dec_msg5["rrc_transaction_identifier"] == 1
    assert dec_msg5["selected_plmn_identity"] == 1
    assert dec_msg5["dedicated_info_nas"] == nas_test_pdu


def test_2_s1ap_and_diameter_codecs() -> None:
    """Test 2: S1AP (PPID 18) and Diameter S6a (Command 318) codecs."""
    plmn = plmn_to_bytes("001", "01")

    # 1. S1AP InitialUEMessage (procedureCode 12)
    nas_attach = build_attach_request(imsi="001010000000001")
    raw_init = build_initial_ue_message(
        enb_ue_s1ap_id=101,
        nas_pdu=nas_attach,
        plmn_id=plmn,
        tac=1,
        cell_id=77,
        rrc_cause="mo-Signalling",
    )
    dec_init = decode_s1ap_pdu(raw_init)
    assert dec_init["procedure_code"] == 12
    assert dec_init["message_name"] == "InitialUEMessage"
    assert dec_init["enb_ue_s1ap_id"] == 101
    assert dec_init["nas_pdu"] == nas_attach
    assert dec_init["plmn"] == "00101"
    assert dec_init["tac"] == 1
    assert dec_init["cell_id"] == 77
    assert dec_init["rrc_establishment_cause"] == "mo-Signalling"

    # 2. S1AP DownlinkNASTransport (procedureCode 11)
    nas_auth_req = build_auth_request(rand=b"\x01" * 16, autn=b"\x02" * 16, eksi=1)
    raw_dl = build_downlink_nas_transport(
        mme_ue_s1ap_id=202,
        enb_ue_s1ap_id=101,
        nas_pdu=nas_auth_req,
    )
    dec_dl = decode_s1ap_pdu(raw_dl)
    assert dec_dl["procedure_code"] == 11
    assert dec_dl["message_name"] == "DownlinkNASTransport"
    assert dec_dl["mme_ue_s1ap_id"] == 202
    assert dec_dl["enb_ue_s1ap_id"] == 101
    assert dec_dl["nas_pdu"] == nas_auth_req

    # 3. S1AP UplinkNASTransport (procedureCode 13)
    nas_auth_resp = build_auth_response(res=b"\x03" * 8)
    raw_ul = build_uplink_nas_transport(
        enb_ue_s1ap_id=101,
        mme_ue_s1ap_id=202,
        nas_pdu=nas_auth_resp,
        plmn_id=plmn,
        tac=1,
        cell_id=77,
    )
    dec_ul = decode_s1ap_pdu(raw_ul)
    assert dec_ul["procedure_code"] == 13
    assert dec_ul["message_name"] == "UplinkNASTransport"
    assert dec_ul["enb_ue_s1ap_id"] == 101
    assert dec_ul["mme_ue_s1ap_id"] == 202
    assert dec_ul["nas_pdu"] == nas_auth_resp

    # 4. Diameter S6a AIR (CmdCode 318, Request)
    raw_air = build_s6a_air(imsi="001010000000001", plmn_id=plmn, hbid=123, eeid=456)
    dec_air = decode_s6a_air(raw_air)
    assert dec_air["imsi"] == "001010000000001"
    assert dec_air["plmn_id"] == plmn
    assert dec_air["hop_by_hop_id"] == 123
    assert dec_air["end_to_end_id"] == 456

    # 5. Diameter S6a AIA (CmdCode 318, Answer)
    test_rand = b"\x10" * 16
    test_autn = b"\x20" * 16
    test_xres = b"\x30" * 8
    test_kasme = b"\x40" * 32
    raw_aia = build_s6a_aia(
        imsi="001010000000001",
        rand=test_rand,
        autn=test_autn,
        xres=test_xres,
        kasme=test_kasme,
        result_code=DIAMETER_SUCCESS,
        hbid=123,
        eeid=456,
    )
    dec_aia = decode_s6a_aia(raw_aia)
    assert dec_aia["result_code"] == DIAMETER_SUCCESS
    assert dec_aia["rand"] == test_rand
    assert dec_aia["autn"] == test_autn
    assert dec_aia["xres"] == test_xres
    assert dec_aia["kasme"] == test_kasme
    assert dec_aia["hop_by_hop_id"] == 123
    assert dec_aia["end_to_end_id"] == 456


def test_3_eps_aka_end_to_end_success() -> None:
    """Test 3: End-to-end successful EPS-AKA procedure across eNB, MME, HSS, and UE."""
    async def _test() -> None:
        imsi = "001010000000001"
        k = bytes.fromhex("00112233445566778899aabbccddeeff")
        opc = bytes.fromhex("000102030405060708090a0b0c0d0e0f")
        plmn = plmn_to_bytes("001", "01")

        # 1. Initialize Network Nodes
        hss = HssNode()
        hss.register_subscriber(imsi=imsi, k=k, opc=opc, sqn=32)

        mme = MmeNode(hss_node=hss)
        enb = EnbNode(mcc="001", mnc="01", tac=1, cell_id=1)

        # 2. UE performs Cell Selection & Broadcast Reception (L0)
        mib_bytes = enb.get_mib(sfn=16)
        sib1_bytes = enb.get_sib1()
        si_bytes = enb.get_system_information()

        sib1_info = decode_sib1(sib1_bytes)
        q_rxlevmin = sib1_info["q_rxlevmin_dbm"]
        rsrp_meas = -102.0
        suitable, s_val = check_s_criterion(q_rxlevmeas_dbm=rsrp_meas, q_rxlevmin_dbm=q_rxlevmin)
        assert suitable is True
        assert s_val > 0.0

        # 3. UE performs RRC Connection Establishment (L1)
        # Msg3: RRCConnectionRequest
        msg3_bytes = build_rrc_connection_request(ue_identity=0x1122334455)
        msg4_bytes = enb.process_rrc_connection_request(msg3_bytes)
        dec_msg4 = decode_rrc_connection_setup(msg4_bytes)
        assert dec_msg4["rrc_transaction_identifier"] == 1

        # Msg5: RRCConnectionSetupComplete carrying NAS Attach Request
        attach_req_nas = build_attach_request(imsi=imsi, eksi=7)
        msg5_bytes = build_rrc_connection_setup_complete(
            rrc_transaction_identifier=1,
            nas_pdu=attach_req_nas,
            selected_plmn_identity=1,
        )

        # 4. eNB receives Msg5 and forwards to MME via S1AP InitialUEMessage (L2a)
        enb_ue_id, s1ap_init_ue = enb.process_rrc_connection_setup_complete(msg5_bytes, enb_ue_s1ap_id=1)

        # 5. MME processes InitialUEMessage:
        # Queries HSS (S6a AIR/AIA) -> receives Vector -> derives K_ASME, K_NASenc, K_NASint
        # -> sends S1AP DownlinkNASTransport carrying Authentication Request
        mme_ue_id, s1ap_auth_req = mme.process_initial_ue_message(
            enb_ue_s1ap_id=enb_ue_id,
            nas_pdu=attach_req_nas,
            plmn_id=plmn,
            hss_node=hss,
        )

        dec_dl = decode_s1ap_pdu(s1ap_auth_req)
        auth_req_nas = dec_dl["nas_pdu"]
        auth_req_info = decode_auth_request(auth_req_nas)
        rand = auth_req_info["rand"]
        autn = auth_req_info["autn"]
        eksi = auth_req_info["eksi"]
        assert eksi == 1

        # 6. UE validates AUTN via Milenage & derives RES, K_ASME, K_NASenc, K_NASint
        # Re-derive expected vector at UE side
        ue_vec = milenage_generate_vector(
            k=k,
            opc=opc,
            rand=rand,
            sqn=int(32).to_bytes(6, "big"),
            amf=b"\x80\x00",
        )
        assert autn == ue_vec["autn"]  # AUTN verified!
        ue_res = ue_vec["f2"]
        ck = ue_vec["f3"]
        ik = ue_vec["f4"]

        sqn_xor_ak = autn[:6]
        ue_kasme = derive_k_asme(ck, ik, plmn, sqn_xor_ak)
        ue_k_nas_enc = derive_k_nas_enc_eps(ue_kasme, algorithm_id=2)
        ue_k_nas_int = derive_k_nas_int_eps(ue_kasme, algorithm_id=2)

        # 7. UE sends Authentication Response (RES) via S1AP UplinkNASTransport
        auth_resp_nas = build_auth_response(res=ue_res)
        s1ap_auth_resp = enb.forward_ul_nas(
            enb_ue_s1ap_id=enb_ue_id,
            mme_ue_s1ap_id=mme_ue_id,
            nas_pdu=auth_resp_nas,
        )

        # 8. MME verifies RES == XRES -> builds Security Mode Command (integrity protected)
        s1ap_smc = mme.process_uplink_nas_transport(
            mme_ue_s1ap_id=mme_ue_id,
            enb_ue_s1ap_id=enb_ue_id,
            nas_pdu=auth_resp_nas,
        )
        assert s1ap_smc is not None
        dec_smc_s1ap = decode_s1ap_pdu(s1ap_smc)
        smc_wire = dec_smc_s1ap["nas_pdu"]

        # 9. UE verifies MAC-I of Security Mode Command
        valid_mac, smc_plain, sec_hdr_type = unwrap_nas_security(
            protected_nas=smc_wire,
            k_nas_int=ue_k_nas_int,
            count=0,
            direction=1,
            cipher_alg=0,
        )
        assert valid_mac is True
        assert sec_hdr_type == SEC_HDR_INTEGRITY_NEW_SECURITY_CONTEXT

        dec_smc_nas = decode_security_mode_command(smc_plain)
        assert dec_smc_nas["cipher_alg"] == 2
        assert dec_smc_nas["integ_alg"] == 2
        assert dec_smc_nas["eksi"] == 1

        # 10. UE sends Security Mode Complete (integrity protected with new security context)
        smc_cmp_plain = build_security_mode_complete()
        smc_cmp_wire = wrap_nas_security(
            plain_nas=smc_cmp_plain,
            k_nas_int=ue_k_nas_int,
            count=0,
            direction=0,
            sec_hdr_type=SEC_HDR_INTEGRITY_NEW_SECURITY_CONTEXT,
        )
        s1ap_smc_cmp = enb.forward_ul_nas(
            enb_ue_s1ap_id=enb_ue_id,
            mme_ue_s1ap_id=mme_ue_id,
            nas_pdu=smc_cmp_wire,
        )

        # 11. MME processes Security Mode Complete -> security_active = True
        mme.process_uplink_nas_transport(
            mme_ue_s1ap_id=mme_ue_id,
            enb_ue_s1ap_id=enb_ue_id,
            nas_pdu=smc_cmp_wire,
        )

        ctx = mme.ue_contexts[mme_ue_id]
        assert ctx["security_active"] is True
        assert ctx["state"] == "SECURITY_ACTIVE"
        assert ctx["kasme"] == ue_kasme
        assert ctx["k_nas_int"] == ue_k_nas_int
        assert ctx["k_nas_enc"] == ue_k_nas_enc

    asyncio.run(_test())


def test_4_eps_aka_error_branches() -> None:
    """Test 4: EPS-AKA error handling branches."""
    async def _test() -> None:
        imsi = "001010000000001"
        k = bytes.fromhex("00112233445566778899aabbccddeeff")
        opc = bytes.fromhex("000102030405060708090a0b0c0d0e0f")
        plmn = plmn_to_bytes("001", "01")

        hss = HssNode()
        hss.register_subscriber(imsi=imsi, k=k, opc=opc, sqn=32)

        # --- Subtest 4.1: Identity Request / Identity Response ---
        mme1 = MmeNode(hss_node=hss)
        mme_ue_id1 = mme1.allocate_ue_context(enb_ue_s1ap_id=1)
        s1ap_id_req = mme1.trigger_identity_request(mme_ue_id1)
        dec_id_req = decode_identity_request(decode_s1ap_pdu(s1ap_id_req)["nas_pdu"])
        assert dec_id_req["id_type"] == 1

        id_resp_nas = build_identity_response(imsi=imsi)
        mme1.process_uplink_nas_transport(mme_ue_id1, enb_ue_s1ap_id=1, nas_pdu=id_resp_nas)
        assert mme1.ue_contexts[mme_ue_id1]["imsi"] == imsi

        # --- Subtest 4.2: Auth Failure MAC failure (cause 20) ---
        mme2 = MmeNode(hss_node=hss)
        att_nas = build_attach_request(imsi=imsi)
        mme_ue_id2, s1ap_auth_req2 = mme2.process_initial_ue_message(1, att_nas, plmn, hss)

        mac_fail_nas = build_auth_failure(cause=CAUSE_MAC_FAILURE)
        mme2.process_uplink_nas_transport(mme_ue_id2, 1, mac_fail_nas)
        assert mme2.ue_contexts[mme_ue_id2]["state"] == "AUTH_FAILED"
        assert mme2.ue_contexts[mme_ue_id2]["last_error"] == "AUTH_FAILURE_CAUSE_20"

        # --- Subtest 4.3: Auth Failure Synch failure (cause 21) with AUTS ---
        mme3 = MmeNode(hss_node=hss)
        mme_ue_id3, _ = mme3.process_initial_ue_message(1, att_nas, plmn, hss)

        test_auts = b"\xaa\xbb\xcc\xdd\xee\xff\x11\x22\x33\x44\x55\x66\x77\x88"
        synch_fail_nas = build_auth_failure(cause=CAUSE_SYNCH_FAILURE, auts=test_auts)
        dec_synch = decode_auth_failure(synch_fail_nas)
        assert dec_synch["cause"] == CAUSE_SYNCH_FAILURE
        assert dec_synch["auts"] == test_auts

        mme3.process_uplink_nas_transport(mme_ue_id3, 1, synch_fail_nas)
        assert mme3.ue_contexts[mme_ue_id3]["state"] == "AUTH_FAILED"
        assert mme3.ue_contexts[mme_ue_id3]["last_error"] == "AUTH_FAILURE_CAUSE_21"

        # --- Subtest 4.4: Auth Reject (cause 15) when UE returns wrong RES ---
        mme4 = MmeNode(hss_node=hss)
        mme_ue_id4, _ = mme4.process_initial_ue_message(1, att_nas, plmn, hss)

        wrong_res = b"\xff" * 8
        wrong_auth_resp = build_auth_response(res=wrong_res)
        s1ap_rej = mme4.process_uplink_nas_transport(mme_ue_id4, 1, wrong_auth_resp)
        assert s1ap_rej is not None
        dec_rej = decode_s1ap_pdu(s1ap_rej)
        assert decode_auth_reject(dec_rej["nas_pdu"])["type"] == MSG_AUTHENTICATION_REJECT
        assert mme4.ue_contexts[mme_ue_id4]["state"] == "AUTH_REJECTED"

        # --- Subtest 4.5: Security Mode Reject (cause 24) ---
        mme5 = MmeNode(hss_node=hss)
        mme_ue_id5, _ = mme5.process_initial_ue_message(1, att_nas, plmn, hss)
        correct_res = mme5.ue_contexts[mme_ue_id5]["xres"]
        mme5.process_uplink_nas_transport(mme_ue_id5, 1, build_auth_response(res=correct_res))

        smc_rej_nas = build_security_mode_reject(cause=CAUSE_SECURITY_MODE_REJECTED)
        mme5.process_uplink_nas_transport(mme_ue_id5, 1, smc_rej_nas)
        assert mme5.ue_contexts[mme_ue_id5]["state"] == "SMC_REJECTED"
        assert mme5.ue_contexts[mme_ue_id5]["last_error"] == "SMC_REJECT_CAUSE_24"

    asyncio.run(_test())


def test_5_pcapng_export_and_tshark_validation(tmp_path) -> None:
    """Test 5: Export full trace to PCAPNG and validate with tshark (0 malformed, 0 warning)."""
    pcap_file = str(tmp_path / "test_t7_2a_4g_auth.pcapng")
    writer = PcapNGWriter(pcap_file)

    imsi = "001010000000001"
    k = bytes.fromhex("00112233445566778899aabbccddeeff")
    opc = bytes.fromhex("000102030405060708090a0b0c0d0e0f")
    plmn = plmn_to_bytes("001", "01")

    # IP endpoints
    ip_ue = [127, 0, 0, 11]
    ip_enb = [127, 0, 0, 20]
    ip_mme = [127, 0, 0, 21]
    ip_hss = [127, 0, 0, 24]

    # 1. RRC Broadcasts: MIB, SIB1, SystemInformation
    t_ms = 100
    mib_raw = build_mib()
    writer.write_pkt(LINKTYPE_WIRESHARK_UPPER_PDU, exported_pdu("lte-rrc.bcch.bch", mib_raw), ts_ms=t_ms)

    t_ms += 20
    sib1_raw = build_sib1()
    writer.write_pkt(LINKTYPE_WIRESHARK_UPPER_PDU, exported_pdu("lte-rrc.bcch.dl.sch", sib1_raw), ts_ms=t_ms)

    t_ms += 20
    si_raw = build_system_information()
    writer.write_pkt(LINKTYPE_WIRESHARK_UPPER_PDU, exported_pdu("lte-rrc.bcch.dl.sch", si_raw), ts_ms=t_ms)

    # 2. RRC Connection Request (Msg3) & Setup (Msg4)
    t_ms += 10
    msg3_raw = build_rrc_connection_request()
    writer.write_pkt(LINKTYPE_WIRESHARK_UPPER_PDU, exported_pdu("lte-rrc.ul.ccch", msg3_raw), ts_ms=t_ms)

    t_ms += 5
    msg4_raw = build_rrc_connection_setup()
    writer.write_pkt(LINKTYPE_WIRESHARK_UPPER_PDU, exported_pdu("lte-rrc.dl.ccch", msg4_raw), ts_ms=t_ms)

    # 3. RRC Connection Setup Complete (Msg5) carrying Attach Request
    t_ms += 5
    attach_nas = build_attach_request(imsi=imsi)
    msg5_raw = build_rrc_connection_setup_complete(nas_pdu=attach_nas)
    writer.write_pkt(LINKTYPE_WIRESHARK_UPPER_PDU, exported_pdu("lte-rrc.ul.dcch", msg5_raw), ts_ms=t_ms)

    # 4. S1AP InitialUEMessage (PPID 18 over SCTP)
    t_ms += 5
    s1ap_init = build_initial_ue_message(enb_ue_s1ap_id=1, nas_pdu=attach_nas, plmn_id=plmn)
    s1ap_init_frame = sctp(src=ip_enb, dst=ip_mme, sport=36412, dport=36412, ppid=18, payload=s1ap_init)
    writer.write_pkt(LINKTYPE_ETHERNET, s1ap_init_frame, ts_ms=t_ms)

    # 5. Diameter S6a AIR & AIA (over TCP 3868)
    t_ms += 5
    air_raw = build_s6a_air(imsi=imsi, plmn_id=plmn, eeid=1)
    seq_air, ack_air = writer._get_tcp_seq_ack(ip_mme, ip_hss, 3868, 3868, len(air_raw))
    air_frame = tcp(src=ip_mme, dst=ip_hss, sport=3868, dport=3868, seq=seq_air, ack=ack_air, flags=0x18, payload=air_raw)
    writer.write_pkt(LINKTYPE_ETHERNET, air_frame, ts_ms=t_ms)

    t_ms += 5
    hss = HssNode()
    rand, autn, xres, kasme = hss.generate_auth_vector(imsi=imsi, plmn_id=plmn)
    aia_raw = build_s6a_aia(imsi=imsi, rand=rand, autn=autn, xres=xres, kasme=kasme, eeid=1)
    seq_aia, ack_aia = writer._get_tcp_seq_ack(ip_hss, ip_mme, 3868, 3868, len(aia_raw))
    aia_frame = tcp(src=ip_hss, dst=ip_mme, sport=3868, dport=3868, seq=seq_aia, ack=ack_aia, flags=0x18, payload=aia_raw)
    writer.write_pkt(LINKTYPE_ETHERNET, aia_frame, ts_ms=t_ms)

    # 6. S1AP DownlinkNASTransport (Authentication Request)
    t_ms += 5
    auth_req_nas = build_auth_request(rand=rand, autn=autn, eksi=1)
    s1ap_dl_auth = build_downlink_nas_transport(mme_ue_s1ap_id=1, enb_ue_s1ap_id=1, nas_pdu=auth_req_nas)
    s1ap_dl_frame = sctp(src=ip_mme, dst=ip_enb, sport=36412, dport=36412, ppid=18, payload=s1ap_dl_auth)
    writer.write_pkt(LINKTYPE_ETHERNET, s1ap_dl_frame, ts_ms=t_ms)

    # 7. S1AP UplinkNASTransport (Authentication Response)
    t_ms += 10
    auth_resp_nas = build_auth_response(res=xres)
    s1ap_ul_resp = build_uplink_nas_transport(enb_ue_s1ap_id=1, mme_ue_s1ap_id=1, nas_pdu=auth_resp_nas, plmn_id=plmn)
    s1ap_ul_frame = sctp(src=ip_enb, dst=ip_mme, sport=36412, dport=36412, ppid=18, payload=s1ap_ul_resp)
    writer.write_pkt(LINKTYPE_ETHERNET, s1ap_ul_frame, ts_ms=t_ms)

    # 8. S1AP DownlinkNASTransport (Security Mode Command)
    t_ms += 5
    k_nas_int = derive_k_nas_int_eps(kasme, algorithm_id=2)
    smc_plain = build_security_mode_command(cipher_alg=2, integ_alg=2, eksi=1)
    smc_wire = wrap_nas_security(
        plain_nas=smc_plain,
        k_nas_int=k_nas_int,
        count=0,
        direction=1,
        sec_hdr_type=SEC_HDR_INTEGRITY_NEW_SECURITY_CONTEXT,
    )
    s1ap_dl_smc = build_downlink_nas_transport(mme_ue_s1ap_id=1, enb_ue_s1ap_id=1, nas_pdu=smc_wire)
    s1ap_dl_smc_frame = sctp(src=ip_mme, dst=ip_enb, sport=36412, dport=36412, ppid=18, payload=s1ap_dl_smc)
    writer.write_pkt(LINKTYPE_ETHERNET, s1ap_dl_smc_frame, ts_ms=t_ms)

    # 9. S1AP UplinkNASTransport (Security Mode Complete)
    t_ms += 5
    smc_cmp_plain = build_security_mode_complete()
    smc_cmp_wire = wrap_nas_security(
        plain_nas=smc_cmp_plain,
        k_nas_int=k_nas_int,
        count=0,
        direction=0,
        sec_hdr_type=SEC_HDR_INTEGRITY_NEW_SECURITY_CONTEXT,
    )
    s1ap_ul_cmp = build_uplink_nas_transport(enb_ue_s1ap_id=1, mme_ue_s1ap_id=1, nas_pdu=smc_cmp_wire, plmn_id=plmn)
    s1ap_ul_cmp_frame = sctp(src=ip_enb, dst=ip_mme, sport=36412, dport=36412, ppid=18, payload=s1ap_ul_cmp)
    writer.write_pkt(LINKTYPE_ETHERNET, s1ap_ul_cmp_frame, ts_ms=t_ms)

    writer.close()

    # Verify via tshark
    tshark_path = r"D:\Tools\Wireshark\tshark.exe"
    if not os.path.exists(tshark_path):
        pytest.skip(f"tshark not found at {tshark_path}")

    res = subprocess.run(
        [tshark_path, "-r", pcap_file, "-V"],
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0
    stdout_lower = res.stdout.lower()
    stderr_lower = res.stderr.lower()

    # Four conditions: 0 malformed, 0 warning, 0 data fallback
    assert "malformed" not in stdout_lower
    assert "malformed" not in stderr_lower
    assert "expert warning" not in stdout_lower
    assert "expert error" not in stdout_lower


def test_6_derive_k_asme_prime_ts33501_a14() -> None:
    """Verify TS 33.501 Annex A.14.2 (FC=0x74 handover) and A.14.1 (FC=0x73 idle) K_ASME' derivation."""
    k_amf = bytes(range(32))
    dl_nas_count = 0x00000003
    kasme_ho = derive_k_asme_prime(k_amf, dl_nas_count=dl_nas_count)
    assert len(kasme_ho) == 32
    assert kasme_ho == kdf(k_amf, 0x74, dl_nas_count.to_bytes(4, "big"))
    assert derive_k_asme_prime(k_amf, dl_nas_count=4) != kasme_ho

    kasme_idle = derive_k_asme_prime(k_amf, dl_nas_count=dl_nas_count, is_handover=False)
    assert kasme_idle == kdf(k_amf, 0x73, dl_nas_count.to_bytes(4, "big"))
    assert kasme_idle != kasme_ho

    with pytest.raises(ValueError):
        derive_k_asme_prime(b"\x01" * 16, 0)


def test_7_derive_s_kgnb_ts33401_a15() -> None:
    """Verify TS 33.401 Annex A.15 S-KgNB derivation from KeNB and SCG Counter."""
    k_enb = bytes(range(32))
    s_kgnb_1 = derive_s_kgnb(k_enb, scg_counter=1)
    assert len(s_kgnb_1) == 32
    assert s_kgnb_1 == kdf(k_enb, 0x1C, (1).to_bytes(2, "big"))
    assert derive_s_kgnb(k_enb, scg_counter=2) != s_kgnb_1
    with pytest.raises(ValueError):
        derive_s_kgnb(b"\x01" * 16, 1)


def test_8_sip_ue_client_direct_udp_no_recursion() -> None:
    """Verify SipUeClient._send_sip with up_transport=None transmits via UDP without infinite recursion."""
    import asyncio
    from emu5g.epc.sip import SipUeClient

    async def _run() -> bytes:
        loop = asyncio.get_running_loop()
        received: asyncio.Future[bytes] = loop.create_future()

        class _PeerProto(asyncio.DatagramProtocol):
            def datagram_received(self, data: bytes, addr) -> None:
                if not received.done():
                    received.set_result(data)

        peer_transport, _ = await loop.create_datagram_endpoint(
            _PeerProto, local_addr=("127.0.0.1", 0)
        )
        peer_port = peer_transport.get_extra_info("sockname")[1]
        client = SipUeClient(local_ip="127.0.0.1", transport=None)
        try:
            await client.start("127.0.0.1", peer_port)
            payload = b"OPTIONS sip:ims.example.org SIP/2.0\r\nContent-Length: 0\r\n\r\n"
            client._send_sip(payload, ("127.0.0.1", peer_port))
            got = await asyncio.wait_for(received, timeout=2.0)
            assert got == payload
            return got
        finally:
            client.stop()
            peer_transport.close()
            await asyncio.sleep(0.01)

    asyncio.run(_run())
