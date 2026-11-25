"""Tests for Task T3.2b: PDU Session Modification and Release (TS 23.502 §4.3.3 / §4.3.4).

Covers:
- Test 1: Full E2E PDU Session Release Flow (UE-initiated, TS 23.502 §4.3.4.2).
- Test 2: SMF-initiated PDU Session Modification Flow (TS 23.502 §4.3.3.2).
- Test 3: Wireshark / tshark Packet Dissection Validation (0 malformed).
- Test 4: Edge Cases: Invalid PDU Session ID rejected with Cause #43, and T3592 retransmission.
"""

import asyncio
import os
import subprocess
from typing import Any, Dict, List, Optional, Tuple
import pytest

from emu5g.amf.pdu import AmfPduController
from emu5g.collector.pcapng import PcapNGWriter
from emu5g.common.simclock import LocalClock
from emu5g.gnb.pdu import GnbPduController
from emu5g.nas.fgsm import (
    CAUSE_INVALID_PDU_SESSION_IDENTITY,
    CAUSE_REGULAR_DEACTIVATION,
    build_dl_nas_transport,
    build_pdu_session_establishment_accept,
    build_pdu_session_establishment_request,
    build_pdu_session_modification_command,
    build_pdu_session_modification_complete,
    build_pdu_session_release_command,
    build_pdu_session_release_complete,
    build_pdu_session_release_reject,
    build_pdu_session_release_request,
    build_ul_nas_transport,
    decode_dl_nas_transport,
    decode_pdu_session_modification_command,
    decode_pdu_session_release_command,
    decode_pdu_session_release_reject,
    decode_pdu_session_release_request,
)
from emu5g.ngap.codec import (
    decode_pdu_session_resource_modify_request,
    decode_pdu_session_resource_modify_response,
    decode_pdu_session_resource_release_command,
    decode_pdu_session_resource_release_response,
    decode_pdu_session_resource_setup_request,
    decode_pdu_session_resource_setup_response,
    encode_pdu_session_resource_modify_request,
    encode_pdu_session_resource_modify_request_transfer,
    encode_pdu_session_resource_modify_response,
    encode_pdu_session_resource_release_command,
    encode_pdu_session_resource_release_command_transfer,
    encode_pdu_session_resource_release_response,
    encode_pdu_session_resource_setup_request,
    encode_pdu_session_resource_setup_request_transfer,
    encode_pdu_session_resource_setup_response,
    encode_pdu_session_resource_setup_response_transfer,
)
from emu5g.pfcp.codec import (
    encode_session_deletion_request,
    encode_session_deletion_response,
    encode_session_modification_request,
)
from emu5g.protocols.pdcp import PdcpEntity
from emu5g.protocols.sdap import SdapEntity
from emu5g.rrc.nr_rrc_dcch import (
    decode_rrc_reconfiguration,
    encode_rrc_reconfiguration,
)
from emu5g.smf.ip_pool import IpPool
from emu5g.smf.n4 import SmfN4Client
from emu5g.smf.sbi import SmfServer
from emu5g.smf.session import SmSessionContext
from emu5g.ue.pdu import UePduManager, UePduSession
from emu5g.upf.n4 import UpfN4Server

TSHARK = os.environ.get("TSHARK", r"D:\Tools\Wireshark\tshark.exe")


class MockUeNas:
    """Mock UE NAS entity with active security context."""

    def __init__(self, supi: str = "imsi-001010000000001"):
        self.supi = supi
        self.ue_id = 1
        self.nas_security_active = True
        self.on_dl_sm_callback = None

    def send_protected_ul_nas(self, plain_pdu: bytes, sec_hdr_type: int = 2) -> bytes:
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
        drb_to_release_list: Optional[List[int]] = None,
    ) -> bytes:
        info = {
            "c_rnti": c_rnti,
            "tx_id": tx_id,
            "srb_id": srb_id,
            "dedicated_nas_list": dedicated_nas_list or [],
            "drb_id": drb_id,
            "pdu_session_id": pdu_session_id,
            "qfi_list": qfi_list,
            "drb_to_release_list": drb_to_release_list or [],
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


def test_1_e2e_pdu_session_release_flow():
    """Test 1: Full E2E PDU Session Release Flow (UE-initiated, TS 23.502 §4.3.4.2)."""
    async def _run():
        clock = LocalClock()
        upf = UpfN4Server(ip="127.0.0.7", port=8805, clock=clock)
        smf_n4 = SmfN4Client(smf_ip="127.0.0.4", smf_port=8805, upf_ip="127.0.0.7", upf_port=8805, clock=clock)
        await upf.start()
        await smf_n4.start()

        ip_pool = IpPool(network="10.45.0.0/16")
        smf = SmfServer(host="127.0.0.4", port=80, ip_pool=ip_pool, n4_client=smf_n4, clock=clock)

        mock_amf_n2 = MockAmfN2Server()
        amf_pdu = AmfPduController(n2_server=mock_amf_n2, smf_url="http://127.0.0.4:80", clock=clock)

        mock_gnb_rrc = MockGnbRrcConn()
        mock_gnb_n2 = MockGnbN2Client()
        gnb_pdu = GnbPduController(n2_client=mock_gnb_n2, rrc_conn=mock_gnb_rrc, clock=clock)

        await amf_pdu.start()
        smf.amf_url = amf_pdu.url

        async def _amf_to_smf_callback(supi, pdu_id, dnn_or_cmd, s_nssai_or_msg, n1_or_none=None):
            if n1_or_none is not None:
                n1_msg = n1_or_none
            elif isinstance(s_nssai_or_msg, (bytes, bytearray)):
                n1_msg = s_nssai_or_msg
            else:
                n1_msg = b""

            sm_type = n1_msg[3] if len(n1_msg) >= 4 else 0
            if sm_type == 0xD1:  # Release Request
                await smf.handle_ue_pdu_session_release_request(supi, pdu_id, cause=36)
            elif sm_type == 0xD4:  # Release Complete
                smf.handle_pdu_session_release_complete(supi, pdu_id)

        amf_pdu.smf_callback = _amf_to_smf_callback

        try:
            # 1. Establish an active PDU session on UPF, SMF, gNB, and UE
            await smf_n4.setup_association()
            ue_ip = ip_pool.allocate("imsi-001010000000001")
            pfcp_res = await smf_n4.establish_session(ue_ip=ue_ip, dnn="internet", qfi=1, ul_mbps=50, dl_mbps=100)
            up_seid = pfcp_res["up_seid"]
            cp_seid = pfcp_res["cp_seid"]
            ul_teid = pfcp_res["allocated_teid"]

            session = SmSessionContext(
                sm_context_ref="ref-rel-1",
                supi="imsi-001010000000001",
                pdu_session_id=1,
                dnn="internet",
                s_nssai=1,
                ue_ip=ue_ip,
                upf_teid_ul=ul_teid,
                upf_ip="127.0.0.7",
                up_seid=up_seid,
                cp_seid=cp_seid,
                qfi=1,
                state="ESTABLISHED",
            )
            smf.sessions["ref-rel-1"] = session

            # Setup gNB tunnel
            gnb_dl_teid = gnb_pdu.teid_allocator.allocate()
            gnb_pdu.tunnels[0x4601] = {
                1: {
                    "pdu_session_id": 1,
                    "drb_id": 1,
                    "dl_teid": gnb_dl_teid,
                    "ul_teid": ul_teid,
                    "upf_ip": "127.0.0.7",
                    "qfi": 1,
                    "amf_ue_id": 1,
                    "ran_ue_id": 1,
                }
            }

            # Setup UE session
            ue_nas = MockUeNas(supi="imsi-001010000000001")
            ue_rrc = MockUeRrc()
            ue_pdu = UePduManager(ue_rrc=ue_rrc, ue_nas=ue_nas)
            ue_nas.on_dl_sm_callback = ue_pdu.handle_dl_nas_sm
            ue_sess = UePduSession(pdu_session_id=1, ue_ip=ue_ip)
            ue_pdu.sessions[1] = ue_sess
            ue_pdu.configure_drb1(pdu_session_id=1, drb_id=1, k_gnb=ue_rrc.k_gnb)

            assert up_seid in upf.sessions
            assert 0x4601 in gnb_pdu.tunnels
            assert ue_pdu.sessions[1].drb_id == 1

            # Step 1: UE initiates Release Request
            ue_rrc.sent_ul_dcch.clear()
            prot_rel_req = ue_pdu.initiate_release(pdu_session_id=1, cause=36)
            assert len(ue_rrc.sent_ul_dcch) == 1

            # Step 2: AMF receives UL NAS Transport (carrying Release Request)
            amf_ctx = mock_amf_n2.ue_contexts[1]
            plain_rel_req = prot_rel_req[7:]  # unprotect
            await amf_pdu.handle_ul_nas_transport(amf_ctx, plain_rel_req)

            # Step 3: Verify SMF deleted session on UPF (PFCP Session Deletion)
            assert up_seid not in upf.sessions

            # Step 4: Verify AMF sent NGAP PDUSessionResourceReleaseCommand to gNB
            assert len(mock_amf_n2.sent_pdus) == 1
            ngap_rel_cmd, ngap_name = mock_amf_n2.sent_pdus[0]
            assert ngap_name == "PDUSessionResourceReleaseCommand"

            # Step 5: gNodeB processes PDUSessionResourceReleaseCommand
            decoded_cmd = decode_pdu_session_resource_release_command(ngap_rel_cmd)
            gnb_pdu.handle_pdu_session_resource_release_command(c_rnti=0x4601, ngap_msg={"named_ies": decoded_cmd})

            # Verify gNB sent RRCReconfiguration with drb_to_release_list=[1]
            assert len(mock_gnb_rrc.sent_reconfigurations) == 1
            reconfig = mock_gnb_rrc.sent_reconfigurations[0]
            assert reconfig["drb_to_release_list"] == [1]

            # Step 6: UE receives RRCReconfiguration (Release Command)
            for nas_item in reconfig["dedicated_nas_list"]:
                ue_nas.handle_dl_nas(nas_item)

            # Verify UE torn down DRB1 and SDAP
            assert ue_sess.drb_id is None
            assert ue_sess.pdcp_entity is None
            assert ue_sess.sdap_entity is None
            assert ue_sess.state == "RELEASED"

            # Step 7: UE sent PDU Session Release Complete
            assert len(ue_rrc.sent_ul_dcch) >= 2
            prot_rel_cpl = ue_rrc.sent_ul_dcch[-1]

            # Step 8: gNodeB completes RRC reconfiguration, sends SetupResponse to AMF
            mock_gnb_n2.sent_ngap.clear()
            await gnb_pdu.handle_rrc_reconfiguration_complete(c_rnti=0x4601)
            assert len(mock_gnb_n2.sent_ngap) == 1
            resp_bytes, resp_name = mock_gnb_n2.sent_ngap[0]
            assert resp_name == "PDUSessionResourceReleaseResponse"
            assert 0x4601 not in gnb_pdu.tunnels  # tunnel deleted

            # Step 9: AMF forwards Release Complete to SMF
            plain_rel_cpl = prot_rel_cpl[7:]
            await amf_pdu.handle_ul_nas_transport(amf_ctx, plain_rel_cpl)

            # Post-release invariants:
            # 1. UPF sessions empty
            assert len(upf.sessions) == 0
            # 2. gNB tunnels empty
            assert len(gnb_pdu.tunnels) == 0
            # 3. SMF sessions empty
            assert len(smf.sessions) == 0
            # 4. IP 10.45.0.2 released and allocatable
            assert not ip_pool.is_allocated(ue_ip)
            assert len(ip_pool.get_active_allocations()) == 0

        finally:
            await smf.stop()
            await amf_pdu.stop()
            await smf_n4.stop()
            await upf.stop()

    asyncio.run(_run())


def test_2_e2e_pdu_session_modification_flow():
    """Test 2: SMF-initiated PDU Session Modification Flow (TS 23.502 §4.3.3.2)."""
    async def _run():
        clock = LocalClock()
        upf = UpfN4Server(ip="127.0.0.7", port=8805, clock=clock)
        smf_n4 = SmfN4Client(smf_ip="127.0.0.4", smf_port=8805, upf_ip="127.0.0.7", upf_port=8805, clock=clock)
        await upf.start()
        await smf_n4.start()

        ip_pool = IpPool(network="10.45.0.0/16")
        smf = SmfServer(host="127.0.0.4", port=80, ip_pool=ip_pool, n4_client=smf_n4, clock=clock)

        mock_amf_n2 = MockAmfN2Server()
        amf_pdu = AmfPduController(n2_server=mock_amf_n2, smf_url="http://127.0.0.4:80", clock=clock)

        mock_gnb_rrc = MockGnbRrcConn()
        mock_gnb_n2 = MockGnbN2Client()
        gnb_pdu = GnbPduController(n2_client=mock_gnb_n2, rrc_conn=mock_gnb_rrc, clock=clock)

        await amf_pdu.start()
        smf.amf_url = amf_pdu.url

        async def _amf_to_smf_callback(supi, pdu_id, dnn_or_cmd, s_nssai_or_msg, n1_or_none=None):
            n1_msg = n1_or_none if n1_or_none is not None else (s_nssai_or_msg if isinstance(s_nssai_or_msg, (bytes, bytearray)) else b"")
            sm_type = n1_msg[3] if len(n1_msg) >= 4 else 0
            if sm_type == 0xCC:  # Modification Complete
                await smf.handle_pdu_session_modification_complete(supi, pdu_id)

        amf_pdu.smf_callback = _amf_to_smf_callback

        try:
            await smf_n4.setup_association()
            ue_ip = ip_pool.allocate("imsi-001010000000001")
            pfcp_res = await smf_n4.establish_session(ue_ip=ue_ip, dnn="internet", qfi=1, ul_mbps=50, dl_mbps=100)
            up_seid = pfcp_res["up_seid"]
            cp_seid = pfcp_res["cp_seid"]
            ul_teid = pfcp_res["allocated_teid"]

            session = SmSessionContext(
                sm_context_ref="ref-mod-1",
                supi="imsi-001010000000001",
                pdu_session_id=1,
                dnn="internet",
                s_nssai=1,
                ue_ip=ue_ip,
                upf_teid_ul=ul_teid,
                upf_ip="127.0.0.7",
                up_seid=up_seid,
                cp_seid=cp_seid,
                dl_mbps=100,
                ul_mbps=50,
                qfi=1,
                state="ACTIVE",
            )
            smf.sessions["ref-mod-1"] = session

            # Initial QER MBR on UPF is 50M UL / 100M DL
            upf_session = upf.sessions[up_seid]
            qer1 = upf_session.qers[1]
            assert qer1.mbr == (50_000_000, 100_000_000)

            # UE side
            ue_nas = MockUeNas(supi="imsi-001010000000001")
            ue_rrc = MockUeRrc()
            ue_pdu = UePduManager(ue_rrc=ue_rrc, ue_nas=ue_nas)
            ue_nas.on_dl_sm_callback = ue_pdu.handle_dl_nas_sm
            ue_sess = UePduSession(pdu_session_id=1, ue_ip=ue_ip)
            ue_pdu.sessions[1] = ue_sess

            # Step 1: SMF initiates QoS modification (200M DL / 100M UL)
            mock_amf_n2.sent_pdus.clear()
            ok = await smf.initiate_modification(
                supi="imsi-001010000000001",
                pdu_session_id=1,
                dl_mbps=200,
                ul_mbps=100,
            )
            assert ok is True
            assert (("imsi-001010000000001", 1)) in smf.t3591_timers  # T3591 running

            # Step 2: AMF sent NGAP PDUSessionResourceModifyRequest to gNB
            assert len(mock_amf_n2.sent_pdus) == 1
            mod_req_pdu, pdu_name = mock_amf_n2.sent_pdus[0]
            assert pdu_name == "PDUSessionResourceModifyRequest"

            # Step 3: gNodeB handles ModifyRequest
            dec_mod_req = decode_pdu_session_resource_modify_request(mod_req_pdu)
            gnb_pdu.handle_pdu_session_resource_modify_request(c_rnti=0x4601, ngap_msg={"named_ies": dec_mod_req})

            # Step 4: UE receives RRCReconfiguration with Modification Command
            assert len(mock_gnb_rrc.sent_reconfigurations) == 1
            reconfig = mock_gnb_rrc.sent_reconfigurations[0]
            for nas_item in reconfig["dedicated_nas_list"]:
                ue_nas.handle_dl_nas(nas_item)

            # Verify UE updated session AMBR and sent Modification Complete
            assert ue_sess.session_ambr is not None
            assert len(ue_rrc.sent_ul_dcch) == 1
            prot_mod_cpl = ue_rrc.sent_ul_dcch[0]

            # Step 5: gNodeB completes modification, sends ModifyResponse
            mock_gnb_n2.sent_ngap.clear()
            await gnb_pdu.handle_rrc_reconfiguration_complete(c_rnti=0x4601)
            assert len(mock_gnb_n2.sent_ngap) == 1
            assert mock_gnb_n2.sent_ngap[0][1] == "PDUSessionResourceModifyResponse"

            # Step 6: AMF relays Modification Complete to SMF
            plain_mod_cpl = prot_mod_cpl[7:]
            await amf_pdu.handle_ul_nas_transport(amf_ctx := mock_amf_n2.ue_contexts[1], plain_mod_cpl)

            # Verify SMF stopped T3591 and updated session AMBR
            assert (("imsi-001010000000001", 1)) not in smf.t3591_timers
            assert session.dl_mbps == 200
            assert session.ul_mbps == 100

            # Verify UPF QER MBR updated to 100M UL / 200M DL
            assert qer1.mbr == (100_000_000, 200_000_000)

        finally:
            await smf.stop()
            await amf_pdu.stop()
            await smf_n4.stop()
            await upf.stop()

    asyncio.run(_run())


def test_3_tshark_dissection_modification_and_release(tmp_path):
    """Test 3: Wireshark/tshark packet dissection validation (0 malformed)."""
    assert os.path.exists(TSHARK), f"tshark not found at {TSHARK}"

    pcap_path = str(tmp_path / "test_t3_2b.pcapng")
    writer = PcapNGWriter(pcap_path)

    # 1. 5GSM Release Request
    rel_req = build_pdu_session_release_request(pdu_session_id=1, pti=1, cause=36)
    dl_transport_rel_req = build_dl_nas_transport(pdu_session_id=1, payload_container=rel_req)
    writer.write_event({"kind": "msg", "proto": "nas-5gs", "raw_hex": dl_transport_rel_req.hex(), "ts_sim_ms": 1000})

    # 2. 5GSM Release Command
    rel_cmd = build_pdu_session_release_command(pdu_session_id=1, pti=1, cause=36)
    dl_transport_rel_cmd = build_dl_nas_transport(pdu_session_id=1, payload_container=rel_cmd)
    writer.write_event({"kind": "msg", "proto": "nas-5gs", "raw_hex": dl_transport_rel_cmd.hex(), "ts_sim_ms": 1100})

    # 3. 5GSM Release Complete
    rel_cpl = build_pdu_session_release_complete(pdu_session_id=1, pti=1)
    dl_transport_rel_cpl = build_dl_nas_transport(pdu_session_id=1, payload_container=rel_cpl)
    writer.write_event({"kind": "msg", "proto": "nas-5gs", "raw_hex": dl_transport_rel_cpl.hex(), "ts_sim_ms": 1200})

    # 4. 5GSM Modification Command
    mod_cmd = build_pdu_session_modification_command(pdu_session_id=1, pti=1, dl_mbps=200, ul_mbps=100, qfi=1)
    dl_transport_mod_cmd = build_dl_nas_transport(pdu_session_id=1, payload_container=mod_cmd)
    writer.write_event({"kind": "msg", "proto": "nas-5gs", "raw_hex": dl_transport_mod_cmd.hex(), "ts_sim_ms": 1300})

    # 5. 5GSM Modification Complete
    mod_cpl = build_pdu_session_modification_complete(pdu_session_id=1, pti=1)
    dl_transport_mod_cpl = build_dl_nas_transport(pdu_session_id=1, payload_container=mod_cpl)
    writer.write_event({"kind": "msg", "proto": "nas-5gs", "raw_hex": dl_transport_mod_cpl.hex(), "ts_sim_ms": 1400})

    # 6. NGAP PDUSessionResourceReleaseCommand
    ngap_rel_cmd = encode_pdu_session_resource_release_command(
        amf_ue_ngap_id=1,
        ran_ue_ngap_id=1,
        pdu_session_id=1,
        nas_pdu=dl_transport_rel_cmd,
    )
    writer.write_event({"kind": "msg", "proto": "ngap", "raw_hex": ngap_rel_cmd.hex(), "ts_sim_ms": 2000})

    # 7. NGAP PDUSessionResourceReleaseResponse
    ngap_rel_res = encode_pdu_session_resource_release_response(
        amf_ue_ngap_id=1,
        ran_ue_ngap_id=1,
        pdu_session_id=1,
    )
    writer.write_event({"kind": "msg", "proto": "ngap", "raw_hex": ngap_rel_res.hex(), "ts_sim_ms": 2100})

    # 8. NGAP PDUSessionResourceModifyRequest
    ngap_mod_req = encode_pdu_session_resource_modify_request(
        amf_ue_ngap_id=1,
        ran_ue_ngap_id=1,
        pdu_session_id=1,
        nas_pdu=dl_transport_mod_cmd,
    )
    writer.write_event({"kind": "msg", "proto": "ngap", "raw_hex": ngap_mod_req.hex(), "ts_sim_ms": 2200})

    # 9. NGAP PDUSessionResourceModifyResponse
    ngap_mod_res = encode_pdu_session_resource_modify_response(
        amf_ue_ngap_id=1,
        ran_ue_ngap_id=1,
        pdu_session_id=1,
    )
    writer.write_event({"kind": "msg", "proto": "ngap", "raw_hex": ngap_mod_res.hex(), "ts_sim_ms": 2300})

    # 10. NR-RRC RRCReconfiguration with drb-ToReleaseList
    rrc_bytes = encode_rrc_reconfiguration(
        tx_id=1,
        srb_id=2,
        dedicated_nas_list=[dl_transport_rel_cmd],
        drb_to_release_list=[1],
    )
    writer.write_event({
        "kind": "msg",
        "proto": "nr-rrc",
        "channel": "nr-rrc.dl.dcch",
        "raw_hex": rrc_bytes.hex(),
        "ts_sim_ms": 3000,
    })

    # 11. PFCP Session Deletion Request & Response
    pfcp_del_req = encode_session_deletion_request(seq_num=10, seid=1, node_id="127.0.0.4")
    writer.write_event({"kind": "msg", "proto": "pfcp", "raw_hex": pfcp_del_req.hex(), "ts_sim_ms": 4000})

    pfcp_del_res = encode_session_deletion_response(seq_num=10, seid=1, node_id="127.0.0.7", cause=1)
    writer.write_event({"kind": "msg", "proto": "pfcp", "raw_hex": pfcp_del_res.hex(), "ts_sim_ms": 4100})

    writer.close()

    # Dissect and assert 0 malformed
    res = subprocess.run(
        [TSHARK, "-r", pcap_path, "-Y", "_ws.malformed"],
        capture_output=True,
        text=True,
    )
    assert res.stdout.strip() == "", f"Malformed packets detected:\n{res.stdout}"

    # Verify procedure codes in trace
    res_ngap = subprocess.run(
        [TSHARK, "-r", pcap_path, "-T", "fields", "-e", "ngap.procedureCode"],
        capture_output=True,
        text=True,
    )
    assert "28" in res_ngap.stdout  # PDUSessionResourceRelease
    assert "26" in res_ngap.stdout  # PDUSessionResourceModify


def test_4_edge_cases_and_timer_retransmission():
    """Test 4: Unknown PDU Session ID rejected with Cause #43 and T3592 retransmission."""
    async def _run():
        clock = LocalClock()
        clock.on_tick(0)

        ip_pool = IpPool(network="10.45.0.0/16")
        smf = SmfServer(host="127.0.0.4", port=80, ip_pool=ip_pool, clock=clock)

        sent_to_amf = []
        from aiohttp import web as _web
        from emu5g.common.multipart import parse_multipart_related as _parse_mp

        async def _amf_sink(request: _web.Request) -> _web.Response:
            supi_arg = request.match_info.get("supi", "")
            ct = request.headers.get("Content-Type", "")
            body = await request.read()
            parts = _parse_mp(ct, body)
            n1_part = next((p for p in parts if p.get("content_id") == "n1msg"), None)
            n2_part = next((p for p in parts if p.get("content_id") == "n2msg"), None)
            n1_b = n1_part["body"] if n1_part else b""
            n2_b = n2_part["body"] if n2_part else None
            pdu_id_val = n1_b[1] & 0x0F if len(n1_b) >= 4 else 1
            sent_to_amf.append((supi_arg, pdu_id_val, n1_b, n2_b))
            return _web.json_response({"cause": "N1_N2_TRANSFER_INITIATED"}, status=200)

        mock_app = _web.Application()
        mock_app.router.add_post("/namf-comm/v1/ue-contexts/{supi}/n1-n2-messages", _amf_sink)
        mock_runner = _web.AppRunner(mock_app)
        await mock_runner.setup()
        mock_site = _web.TCPSite(mock_runner, "127.0.0.5", 0)
        await mock_site.start()
        sink_port = mock_site._server.sockets[0].getsockname()[1]
        smf.amf_url = f"http://127.0.0.5:{sink_port}"

        try:
            # 1. Edge Case: UE requests release for non-existent PDU Session ID 7 -> Reject #43
            ok = await smf.handle_ue_pdu_session_release_request(
                supi="imsi-001010000000001",
                pdu_session_id=7,
            )
            assert ok is False
            assert len(sent_to_amf) == 1
            supi, pdu_id, n1_msg, n2_transfer = sent_to_amf[0]
            assert pdu_id == 7
            assert n2_transfer is None
            dec_rej = decode_pdu_session_release_reject(n1_msg)
            assert dec_rej["cause"] == CAUSE_INVALID_PDU_SESSION_IDENTITY  # 43

            # 2. Timer T3592 retransmission:
            # Create a valid session ID 1
            session = SmSessionContext(
                sm_context_ref="ref-timer-1",
                supi="imsi-001010000000001",
                pdu_session_id=1,
                dnn="internet",
                s_nssai=1,
                ue_ip="10.45.0.2",
                state="ACTIVE",
            )
            smf.sessions["ref-timer-1"] = session

            sent_to_amf.clear()
            await smf.handle_ue_pdu_session_release_request(
                supi="imsi-001010000000001",
                pdu_session_id=1,
            )
            assert len(sent_to_amf) == 1
            assert (("imsi-001010000000001", 1)) in smf.t3592_timers

            # Advance virtual clock past 5000 ms -> 1st retransmission
            clock.on_tick(5001)
            for _ in range(30):
                await asyncio.sleep(0.01)
                if len(sent_to_amf) >= 2:
                    break
            assert len(sent_to_amf) == 2
            assert smf.t3592_retrans_count[("imsi-001010000000001", 1)] == 1

            # Advance virtual clock past 10000 ms -> 2nd retransmission
            clock.on_tick(11000)
            for _ in range(30):
                await asyncio.sleep(0.01)
                if len(sent_to_amf) >= 3:
                    break
            assert len(sent_to_amf) == 3
            assert smf.t3592_retrans_count[("imsi-001010000000001", 1)] == 2

            # When Complete arrives, timer and retrans counter are cleared
            smf.handle_pdu_session_release_complete(
                supi="imsi-001010000000001",
                pdu_session_id=1,
            )
            assert (("imsi-001010000000001", 1)) not in smf.t3592_timers
            assert (("imsi-001010000000001", 1)) not in smf.t3592_retrans_count
            assert "ref-timer-1" not in smf.sessions
        finally:
            await smf.stop()
            await mock_runner.cleanup()

    asyncio.run(_run())
