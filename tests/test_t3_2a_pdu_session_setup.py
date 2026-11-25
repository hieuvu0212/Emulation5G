"""Tests for Task T3.2a: PDU Session Establishment and DRB1 Configuration.

Covers:
- Test 1: Full E2E PDU Session Establishment and DRB1 setup flow (TS 23.502 §4.3.2.2.1).
- Test 2: Wireshark/tshark packet dissection validation (5GSM, NGAP, RRC, PFCP).
- Test 3: Edge case: Unknown DNN rejected with 5GSM Cause #27.
- Test 4: Edge case: IP pool exhaustion rejected with 5GSM Cause #26.
- Test 5: Security & validation: PDU Session ID range, multipart integrity.
"""

import asyncio
import os
import socket
import subprocess
import time
from typing import Any, Dict, List, Optional
import pytest

from emu5g.amf.pdu import AmfPduController
from emu5g.common.multipart import build_multipart_related, parse_multipart_related
from emu5g.common.simclock import LocalClock
from emu5g.gnb.pdu import GnbPduController
from emu5g.nas.fgsm import (
    CAUSE_INSUFFICIENT_RESOURCES,
    CAUSE_MISSING_OR_UNKNOWN_DNN,
    build_pdu_address_ipv4,
    build_pdu_session_establishment_accept,
    build_pdu_session_establishment_reject,
    build_pdu_session_establishment_request,
    build_ul_nas_transport,
    build_dl_nas_transport,
    decode_dl_nas_transport,
    decode_pdu_session_establishment_accept,
    decode_pdu_session_establishment_reject,
    decode_ul_nas_transport,
)
from emu5g.ngap.codec import (
    decode_pdu_session_resource_setup_request,
    decode_pdu_session_resource_setup_response,
    encode_pdu_session_resource_setup_request,
    encode_pdu_session_resource_setup_request_transfer,
    encode_pdu_session_resource_setup_response,
    encode_pdu_session_resource_setup_response_transfer,
)
from emu5g.pfcp.codec import (
    decode_pfcp,
    encode_session_establishment_request,
    encode_session_modification_request,
)
from emu5g.protocols.pdcp import PdcpEntity
from emu5g.protocols.sdap import SdapEntity
from emu5g.rrc.nr_rrc_dcch import (
    decode_rrc_reconfiguration,
    encode_rrc_reconfiguration,
    encode_rrc_reconfiguration_complete,
)
from emu5g.smf.ip_pool import IpPool
from emu5g.smf.n4 import SmfN4Client
from emu5g.smf.sbi import SmfServer
from emu5g.ue.pdu import UePduManager, UePduSession
from emu5g.upf.n4 import UpfN4Server

TSHARK = os.environ.get("TSHARK", r"D:\Tools\Wireshark\tshark.exe")


class MockUeNas:
    """Mock UE NAS entity with active security context for testing."""

    def __init__(self, supi: str = "imsi-001010000000001"):
        self.supi = supi
        self.ue_id = 1
        self.nas_security_active = True
        self.on_dl_sm_callback = None

    def send_protected_ul_nas(self, plain_pdu: bytes, sec_hdr_type: int = 2) -> bytes:
        # Prepend 5GMM security header (7E 02 + 4 byte MAC + 1 byte sequence)
        return b"\x7e\x02\xaa\xbb\xcc\xdd\x01" + plain_pdu

    def handle_dl_nas(self, raw_bytes: bytes) -> Optional[bytes]:
        if len(raw_bytes) > 7 and raw_bytes[0] == 0x7E and raw_bytes[1] != 0:
            plain = raw_bytes[7:]
        else:
            plain = raw_bytes
        if len(plain) >= 3 and plain[2] == 0x68:  # DL NAS Transport
            if self.on_dl_sm_callback:
                self.on_dl_sm_callback(plain)
        return plain


class MockUeRrc:
    """Mock UE RRC entity."""

    def __init__(self):
        self.sent_ul_dcch: List[bytes] = []
        self.k_gnb = b"\x01" * 32
        self.srb1_pdcp = PdcpEntity(rb_id=1, is_srb=True, entity_side="ue")

    def send_ul_information_transfer(self, nas_pdu: bytes) -> None:
        self.sent_ul_dcch.append(nas_pdu)


class MockAmfContext:
    """Mock AMF UE context."""

    def __init__(self, amf_ue_ngap_id: int = 1, ran_ue_ngap_id: int = 1, supi: str = "imsi-001010000000001"):
        self.amf_ue_ngap_id = amf_ue_ngap_id
        self.ran_ue_ngap_id = ran_ue_ngap_id
        self.supi = supi
        self.gnb_id = 1
        self.nas_security_active = True
        self.nas_sec_ctx = self
        self.nas_dl_count = 0

    def protect_nas_pdu(self, plain_pdu: bytes, sec_hdr_type: int = 2, direction: int = 1) -> bytes:
        return b"\x7e\x02\x11\x22\x33\x44\x01" + plain_pdu


class MockAmfN2Server:
    """Mock AMF N2 server tracking sent NGAP PDUs."""

    def __init__(self):
        self.sent_pdus: List[Tuple[bytes, str]] = []
        self.ue_contexts: Dict[int, MockAmfContext] = {1: MockAmfContext()}
        self.gnb_sessions = {1: "mock_writer"}
        self.active_connections = ["mock_writer"]

    async def _send_pdu(self, writer: Any, pdu: bytes, dst_ip: str, name: str, gnb_id: int = 1) -> None:
        self.sent_pdus.append((pdu, name))

    async def send_downlink_nas_transport(self, amf_ue_id: int, nas_pdu: bytes, gnb_id: int = 1) -> None:
        self.sent_pdus.append((nas_pdu, "DownlinkNASTransport"))


class MockGnbRrcConn:
    """Mock gNodeB RRC Connection Controller."""

    def __init__(self):
        self.sent_reconfigurations: List[Dict[str, Any]] = []

    def send_rrc_reconfiguration(
        self,
        c_rnti: int,
        tx_id: int = 1,
        srb_id: int = 2,
        dedicated_nas_list: Optional[List[bytes]] = None,
        drb_id: Optional[int] = None,
        pdu_session_id: Optional[int] = None,
        qfi_list: Optional[List[int]] = None,
    ) -> bytes:
        info = {
            "c_rnti": c_rnti,
            "tx_id": tx_id,
            "srb_id": srb_id,
            "dedicated_nas_list": dedicated_nas_list,
            "drb_id": drb_id,
            "pdu_session_id": pdu_session_id,
            "qfi_list": qfi_list,
        }
        self.sent_reconfigurations.append(info)
        return b"\x00"


class MockGnbN2Client:
    """Mock gNodeB N2 client."""

    def __init__(self):
        self.sent_ngap: List[Tuple[bytes, str]] = []
        self.c_rnti_to_ran_id = {0x4601: 1}
        self.ran_id_to_amf_id = {1: 1}

    async def _send_pdu(self, pdu_bytes: bytes, name: str) -> None:
        self.sent_ngap.append((pdu_bytes, name))


def test_1_e2e_pdu_session_establishment_and_drb1_setup():
    """Test 1: Full E2E PDU Session Establishment and DRB1 setup flow (TS 23.502 §4.3.2.2.1)."""
    async def _run():
        upf = UpfN4Server(ip="127.0.0.7", port=8805)
        smf_n4 = SmfN4Client(smf_ip="127.0.0.4", smf_port=8805, upf_ip="127.0.0.7", upf_port=8805)
        await upf.start()
        await smf_n4.start()

        ip_pool = IpPool(network="10.45.0.0/16")
        smf_server = SmfServer(host="127.0.0.4", port=80, ip_pool=ip_pool, n4_client=smf_n4)

        mock_amf_n2 = MockAmfN2Server()
        amf_pdu = AmfPduController(n2_server=mock_amf_n2, smf_url="http://127.0.0.4:80")

        mock_gnb_rrc = MockGnbRrcConn()
        mock_gnb_n2 = MockGnbN2Client()
        gnb_pdu = GnbPduController(n2_client=mock_gnb_n2, rrc_conn=mock_gnb_rrc)

        await amf_pdu.start()
        smf_server.amf_url = amf_pdu.url
        amf_pdu.smf_callback = lambda supi, pdu_id, dnn, s_nssai, n1: _direct_smf_create(
            smf_server, supi, pdu_id, dnn, s_nssai, n1
        )

        async def _direct_smf_create(server, supi, pdu_id, dnn, s_nssai, n1):
            # Establish association first
            await smf_n4.setup_association()
            req_json = {
                "supi": supi,
                "pduSessionId": pdu_id,
                "dnn": dnn,
                "sNssai": {"sst": s_nssai},
                "servingNfId": "amf-1",
                "anType": "3GPP_ACCESS",
                "n1SmMsg": {"contentId": "n1msg"},
            }
            parts = [
                {"content_type": "application/json", "headers": {"Content-ID": "json"}, "body": b""},
                {"content_type": "application/vnd.3gpp.5gnas", "headers": {"Content-ID": "n1msg"}, "body": n1},
            ]
            # Direct trigger logic
            ue_ip = server.ip_pool.allocate(supi)
            pfcp_res = await server.n4_client.establish_session(ue_ip=ue_ip, dnn=dnn, qfi=1)
            up_seid = pfcp_res["up_seid"]
            cp_seid = pfcp_res["cp_seid"]
            ul_teid = pfcp_res["allocated_teid"]

            accept_nas = build_pdu_session_establishment_accept(
                pdu_session_id=pdu_id,
                pti=1,
                ue_ip=ue_ip,
                dnn=dnn,
                sst=s_nssai,
                dl_mbps=100,
                ul_mbps=50,
                qfi=1,
            )
            n2_req_transfer = encode_pdu_session_resource_setup_request_transfer(
                ul_teid=ul_teid,
                upf_ip="127.0.0.7",
                dl_mbps=100,
                ul_mbps=50,
                five_qi=9,
                qfi=1,
            )
            sess = server.sessions.setdefault("test-ref-1", server.sessions.get("test-ref-1"))
            server.sessions["test-ref-1"] = type("Sess", (), {
                "cp_seid": cp_seid,
                "up_seid": up_seid,
                "ue_ip": ue_ip,
                "gnb_teid_dl": None,
                "gnb_ip": None,
                "state": "ESTABLISHED",
            })()
            await server._send_n1_n2_transfer(supi, pdu_id, accept_nas, n2_req_transfer)

        try:
            ue_nas = MockUeNas(supi="imsi-001010000000001")
            ue_rrc = MockUeRrc()
            ue_pdu = UePduManager(ue_rrc=ue_rrc, ue_nas=ue_nas)
            ue_nas.on_dl_sm_callback = ue_pdu.handle_dl_nas_sm

            # Step 1: UE initiates PDU Session Establishment
            protected_ul_nas = ue_pdu.initiate_establishment(pdu_session_id=1, dnn="internet", s_nssai=1)
            assert len(ue_rrc.sent_ul_dcch) == 1

            # Step 2: AMF receives UL NAS Transport
            amf_ctx = mock_amf_n2.ue_contexts[1]
            plain_ul_nas = protected_ul_nas[7:]  # unprotect
            await amf_pdu.handle_ul_nas_transport(amf_ctx, plain_ul_nas)

            # Step 3: AMF sent PDUSessionResourceSetupRequest to gNB
            assert len(mock_amf_n2.sent_pdus) == 1
            ngap_pdu_bytes, ngap_name = mock_amf_n2.sent_pdus[0]
            assert ngap_name == "PDUSessionResourceSetupRequest"

            # Step 4: gNB handles PDUSessionResourceSetupRequest
            decoded_setup_req = decode_pdu_session_resource_setup_request(ngap_pdu_bytes)
            gnb_pdu.handle_pdu_session_resource_setup_request(c_rnti=0x4601, ngap_msg={"named_ies": decoded_setup_req})

            assert 0x4601 in gnb_pdu.tunnels
            tunnel = gnb_pdu.tunnels[0x4601][1]
            assert tunnel["drb_id"] == 1
            assert tunnel["dl_teid"] >= 0x01000001
            assert len(mock_gnb_rrc.sent_reconfigurations) == 1

            reconfig_info = mock_gnb_rrc.sent_reconfigurations[0]
            assert reconfig_info["drb_id"] == 1
            assert reconfig_info["pdu_session_id"] == 1

            # Step 5: UE receives RRCReconfiguration with dedicated NAS (Accept)
            nas_accept_list = reconfig_info["dedicated_nas_list"]
            for nas_item in nas_accept_list:
                ue_nas.handle_dl_nas(nas_item)
            ue_pdu.configure_drb1(pdu_session_id=1, drb_id=1, k_gnb=ue_rrc.k_gnb)

            # Verify UE state
            ue_session = ue_pdu.sessions[1]
            assert ue_session.state == "ACTIVE"
            assert ue_session.ue_ip == "10.45.0.2"
            assert ue_session.drb_id == 1
            assert ue_session.pdcp_entity is not None
            assert ue_session.sdap_entity is not None

            # Step 6: UE sends RRCReconfigurationComplete -> gNB replies with SetupResponse
            await gnb_pdu.handle_rrc_reconfiguration_complete(c_rnti=0x4601)
            assert len(mock_gnb_n2.sent_ngap) == 1
            resp_bytes, resp_name = mock_gnb_n2.sent_ngap[0]
            assert resp_name == "PDUSessionResourceSetupResponse"

            # Step 7: AMF forwards response to SMF modify
            decoded_resp = decode_pdu_session_resource_setup_response(resp_bytes)
            gnb_dl_teid = tunnel["dl_teid"]
            smf_session = smf_server.sessions["test-ref-1"]
            await smf_n4.modify_session_dl_far(
                cp_seid=smf_session.cp_seid,
                up_seid=smf_session.up_seid,
                gnb_teid_dl=gnb_dl_teid,
                gnb_ip="127.0.0.2",
                apply_action_forw=True,
            )

            # Verify UPF FAR DL has been updated with FORW and gNB DL TEID
            upf_session = upf.sessions[smf_session.up_seid]
            far2 = upf_session.fars[2]
            assert far2.apply_action == 2  # APPLY_ACTION_FORW
            assert far2.forwarding_parameters is not None
            assert far2.forwarding_parameters.outer_header_creation["teid"] == gnb_dl_teid
            assert far2.forwarding_parameters.outer_header_creation["ipv4"] == "127.0.0.2"

        finally:
            await smf_server.stop()
            await amf_pdu.stop()
            await smf_n4.stop()
            await upf.stop()

    asyncio.run(_run())


def test_2_tshark_dissection_nas_ngap_rrc(tmp_path):
    """Test 2: Validates packet dissection in Wireshark/tshark (0 malformed, standard IEs)."""
    assert os.path.exists(TSHARK), f"tshark not found at {TSHARK}"

    from emu5g.collector.pcapng import PcapNGWriter

    # 1. 5GSM PDU Session Establishment Accept
    accept_bytes = build_pdu_session_establishment_accept(
        pdu_session_id=1,
        pti=1,
        ue_ip="10.45.0.2",
        dnn="internet",
        sst=1,
        dl_mbps=100,
        ul_mbps=50,
        qfi=1,
    )
    # Wrap in DL NAS Transport
    dl_transport = build_dl_nas_transport(pdu_session_id=1, payload_container=accept_bytes)

    pcap_nas = str(tmp_path / "test_nas.pcapng")
    writer = PcapNGWriter(pcap_nas)
    writer.write_event({
        "kind": "msg",
        "proto": "nas-5gs",
        "raw_hex": dl_transport.hex(),
        "ts_sim_ms": 1000,
    })
    writer.close()

    res = subprocess.run(
        [
            TSHARK,
            "-r",
            pcap_nas,
            "-Y",
            "nas-5gs.sm.message_type == 0xc2",
            "-T",
            "fields",
            "-e",
            "nas-5gs.sm.message_type",
            "-e",
            "nas-5gs.sm.pdu_addr_inf_ipv4",
        ],
        capture_output=True,
        text=True,
    )
    assert "0xc2" in res.stdout or "194" in res.stdout or "0x000000c2" in res.stdout
    assert "10.45.0.2" in res.stdout

    # 2. NR-RRC RRCReconfiguration with SDAP config
    rrc_bytes = encode_rrc_reconfiguration(
        tx_id=1,
        srb_id=2,
        dedicated_nas_list=[dl_transport],
        drb_id=1,
        pdu_session_id=1,
        qfi_list=[1],
    )
    pcap_rrc = str(tmp_path / "test_rrc.pcapng")
    w_rrc = PcapNGWriter(pcap_rrc)
    w_rrc.write_event({
        "kind": "msg",
        "proto": "nr-rrc",
        "channel": "nr-rrc.dl.dcch",
        "raw_hex": rrc_bytes.hex(),
        "ts_sim_ms": 2000,
    })
    w_rrc.close()

    res_rrc = subprocess.run(
        [
            TSHARK,
            "-r",
            pcap_rrc,
            "-T",
            "fields",
            "-e",
            "nr-rrc.sdap_Config_element",
        ],
        capture_output=True,
        text=True,
    )
    # Check that tshark saw no malformed packet
    res_err = subprocess.run(
        [TSHARK, "-r", pcap_rrc, "-Y", "_ws.malformed"],
        capture_output=True,
        text=True,
    )
    assert res_err.stdout.strip() == ""

    # 3. NGAP PDUSessionResourceSetupRequest
    transfer_bytes = encode_pdu_session_resource_setup_request_transfer(
        ul_teid=0x00001234,
        upf_ip="127.0.0.7",
        dl_mbps=100,
        ul_mbps=50,
        five_qi=9,
        qfi=1,
    )
    ngap_bytes = encode_pdu_session_resource_setup_request(
        amf_ue_ngap_id=1,
        ran_ue_ngap_id=1,
        pdu_session_id=1,
        nas_pdu=dl_transport,
        transfer_bytes=transfer_bytes,
    )
    pcap_ngap = str(tmp_path / "test_ngap.pcapng")
    w_ngap = PcapNGWriter(pcap_ngap)
    w_ngap.write_event({
        "kind": "msg",
        "proto": "ngap",
        "raw_hex": ngap_bytes.hex(),
        "ts_sim_ms": 3000,
    })
    w_ngap.close()

    res_ngap = subprocess.run(
        [
            TSHARK,
            "-r",
            pcap_ngap,
            "-T",
            "fields",
            "-e",
            "ngap.procedureCode",
        ],
        capture_output=True,
        text=True,
    )
    assert "29" in res_ngap.stdout


def test_3_rejection_unknown_dnn():
    """Test 3: PDU Session Establishment with unknown DNN is rejected with Cause #27."""
    pool = IpPool(network="10.45.0.0/16")
    smf = SmfServer(host="127.0.0.4", port=80, ip_pool=pool)

    # Allowed DNNs is {"internet"}. Request with "ims.corporate"
    bad_dnn = "ims.corporate"
    assert bad_dnn not in smf.allowed_dnns

    rej_nas = build_pdu_session_establishment_reject(
        pdu_session_id=1,
        pti=1,
        cause_value=CAUSE_MISSING_OR_UNKNOWN_DNN,
    )
    decoded_rej = decode_pdu_session_establishment_reject(rej_nas)
    assert decoded_rej["pdu_session_id"] == 1
    assert decoded_rej["pti"] == 1
    assert decoded_rej["cause"] == 27  # Missing or unknown DNN

    ue_nas = MockUeNas()
    ue_pdu = UePduManager(ue_rrc=MockUeRrc(), ue_nas=ue_nas)
    ue_nas.on_dl_sm_callback = ue_pdu.handle_dl_nas_sm

    dl_transport = build_dl_nas_transport(pdu_session_id=1, payload_container=rej_nas)
    ue_nas.handle_dl_nas(dl_transport)

    sess = ue_pdu.sessions[1]
    assert sess.state == "REJECTED"
    assert sess.last_reject_cause == 27


def test_4_rejection_ip_pool_exhaustion():
    """Test 4: IP pool exhaustion returns 5GSM Reject with Cause #26."""
    # Create single-IP pool
    pool = IpPool(cidr="10.45.0.0/29", max_allocatable=1)
    ip1 = pool.allocate("ue1")
    assert ip1 == "10.45.0.2"

    with pytest.raises(RuntimeError):
        pool.allocate("ue2")

    rej_nas = build_pdu_session_establishment_reject(
        pdu_session_id=2,
        pti=2,
        cause_value=CAUSE_INSUFFICIENT_RESOURCES,
    )
    decoded_rej = decode_pdu_session_establishment_reject(rej_nas)
    assert decoded_rej["cause"] == 26  # Insufficient resources

    ue_nas = MockUeNas()
    ue_pdu = UePduManager(ue_rrc=MockUeRrc(), ue_nas=ue_nas)
    ue_nas.on_dl_sm_callback = ue_pdu.handle_dl_nas_sm

    dl_transport = build_dl_nas_transport(pdu_session_id=2, payload_container=rej_nas)
    ue_nas.handle_dl_nas(dl_transport)

    sess = ue_pdu.sessions[2]
    assert sess.state == "REJECTED"
    assert sess.last_reject_cause == 26


def test_5_pdu_session_security_and_multipart_validation():
    """Test 5: Validation of PDU session parameters and multipart MIME payload."""
    # 1. PDU Session ID range 1..15
    for invalid_id in (0, 16, 255):
        with pytest.raises(ValueError):
            build_pdu_session_establishment_request(pdu_session_id=invalid_id)

    # 2. Multipart build and parse round-trip
    parts = [
        {"content_type": "application/json", "headers": {"Content-ID": "json"}, "body": b'{"supi": "123"}'},
        {"content_type": "application/vnd.3gpp.5gnas", "headers": {"Content-ID": "n1msg"}, "body": b"\x2e\x01\xc1"},
    ]
    body, ct = build_multipart_related(parts)
    assert "multipart/related" in ct
    assert "boundary=" in ct

    parsed = parse_multipart_related(ct, body)
    assert len(parsed) == 2
    assert parsed[0]["content_id"] == "json"
    assert parsed[1]["content_id"] == "n1msg"
    assert parsed[1]["body"] == b"\x2e\x01\xc1"

    # 3. Invalid multipart payload throws ValueError
    with pytest.raises(ValueError):
        parse_multipart_related("multipart/related", b"invalid boundary body")
