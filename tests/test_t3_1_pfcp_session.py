"""Test suite for Task T3.1: PFCP Association and Session Establishment.

Tests PFCP codec, end-to-end SMF and UPF communication over UDP port 8805,
retransmission T1/N1, duplicate deduplication, security constraints,
and Wireshark/tshark packet dissection according to 3GPP TS 29.244.
"""

import asyncio
import os
import pathlib
import socket
import subprocess
import time
from typing import Any, Dict, List
import pytest

from emu5g.collector.pcapng import PcapNGWriter
from emu5g.pfcp.codec import (
    CAUSE_NO_ESTABLISHED_PFCP_ASSOCIATION,
    CAUSE_REQUEST_ACCEPTED,
    CAUSE_SESSION_CONTEXT_NOT_FOUND,
    OUTER_HEADER_REMOVAL_GTPU_UDP_IPV4,
    PFCP_ASSOCIATION_SETUP_REQ,
    PFCP_ASSOCIATION_SETUP_RESP,
    PFCP_SESSION_ESTABLISHMENT_REQ,
    PFCP_SESSION_ESTABLISHMENT_RESP,
    decode_pfcp,
    encode_association_setup_request,
    encode_association_setup_response,
    encode_heartbeat_request,
    encode_heartbeat_response,
    encode_session_establishment_request,
    encode_session_establishment_response,
    get_header_info,
    get_ies,
    ntp_to_unix,
    unix_to_ntp,
)
from emu5g.common.simclock import LocalClock
from emu5g.smf.n4 import SmfN4Client
from emu5g.upf.n4 import UpfN4Server
from emu5g.upf.rules import (
    APPLY_ACTION_BUFF,
    APPLY_ACTION_FORW,
    INTERFACE_ACCESS,
    INTERFACE_CORE,
    MAX_PDRS_PER_SESSION,
    FAR,
    PDI,
    PDR,
    QER,
    SessionContext,
)


TSHARK_PATH = r"D:\Tools\Wireshark\tshark.exe"


def run_tshark(pcap_path: pathlib.Path, extra_args: List[str] = None) -> str:
    """Run tshark on a pcapng file and return stdout text."""
    if not os.path.exists(TSHARK_PATH):
        pytest.skip("tshark not installed at D:\\Tools\\Wireshark\\tshark.exe")
    cmd = [TSHARK_PATH, "-r", str(pcap_path)]
    if extra_args:
        cmd.extend(extra_args)
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=True)
    return proc.stdout


def test_1_pfcp_codec_encode_decode_unit_and_tshark(tmp_path):
    """Test unit encoding and decoding of all PFCP messages and verify with tshark."""
    t_now = time.time()
    recovery_ts = unix_to_ntp(t_now)
    assert abs(ntp_to_unix(recovery_ts) - t_now) < 2.0

    # 1. Association Setup Request & Response
    req_b = encode_association_setup_request(
        seq_num=101,
        node_id="127.0.0.4",
        recovery_time_stamp=recovery_ts,
    )
    req_msg, err = decode_pfcp(req_b)
    assert err is None
    hdr = get_header_info(req_msg)
    assert hdr["msg_type"] == PFCP_ASSOCIATION_SETUP_REQ
    assert hdr["seq_num"] == 101
    assert hdr["s_flag"] is False

    resp_b = encode_association_setup_response(
        seq_num=101,
        node_id="127.0.0.7",
        cause=CAUSE_REQUEST_ACCEPTED,
        recovery_time_stamp=recovery_ts,
    )
    resp_msg, err = decode_pfcp(resp_b)
    assert err is None
    hdr = get_header_info(resp_msg)
    assert hdr["msg_type"] == PFCP_ASSOCIATION_SETUP_RESP
    assert hdr["seq_num"] == 101

    # 2. Session Establishment Request & Response
    pdr_list = [
        {
            "pdr_id": 1,
            "precedence": 100,
            "pdi": {
                "source_interface": INTERFACE_ACCESS,
                "choose_fteid": True,
                "network_instance": "internet",
                "ue_ip": "10.45.0.2",
                "sd": 0,
            },
            "outer_header_removal": OUTER_HEADER_REMOVAL_GTPU_UDP_IPV4,
            "far_id": 1,
            "qer_id": 1,
        },
        {
            "pdr_id": 2,
            "precedence": 100,
            "pdi": {
                "source_interface": INTERFACE_CORE,
                "ue_ip": "10.45.0.2",
                "sd": 1,
            },
            "far_id": 2,
            "qer_id": 1,
        },
    ]
    far_list = [
        {
            "far_id": 1,
            "apply_action": {"FORW": 1},
            "forwarding_parameters": {"destination_interface": INTERFACE_CORE},
        },
        {
            "far_id": 2,
            "apply_action": {"BUFF": 1},
        },
    ]
    qer_list = [
        {
            "qer_id": 1,
            "ul_gate": 0,
            "dl_gate": 0,
            "mbr": (100_000_000, 100_000_000),
            "qfi": 1,
        }
    ]

    sreq_b = encode_session_establishment_request(
        seq_num=201,
        seid=0,
        node_id="127.0.0.4",
        cp_fseid=(1001, "127.0.0.4"),
        pdr_list=pdr_list,
        far_list=far_list,
        qer_list=qer_list,
    )
    sreq_msg, err = decode_pfcp(sreq_b)
    assert err is None
    shdr = get_header_info(sreq_msg)
    assert shdr["msg_type"] == PFCP_SESSION_ESTABLISHMENT_REQ
    assert shdr["seq_num"] == 201
    assert shdr["seid"] == 0
    assert shdr["s_flag"] is True

    sresp_b = encode_session_establishment_response(
        seq_num=201,
        seid=1001,
        node_id="127.0.0.7",
        cause=CAUSE_REQUEST_ACCEPTED,
        up_fseid=(2001, "127.0.0.7"),
        created_pdrs=[{"pdr_id": 1, "fteid": (5001, "127.0.0.7")}],
    )
    sresp_msg, err = decode_pfcp(sresp_b)
    assert err is None
    srhdr = get_header_info(sresp_msg)
    assert srhdr["msg_type"] == PFCP_SESSION_ESTABLISHMENT_RESP
    assert srhdr["seq_num"] == 201
    assert srhdr["seid"] == 1001

    # 3. Heartbeat Request & Response
    hb_req_b = encode_heartbeat_request(seq_num=301, recovery_time_stamp=recovery_ts)
    hb_resp_b = encode_heartbeat_response(seq_num=301, recovery_time_stamp=recovery_ts)
    hb_msg, err = decode_pfcp(hb_req_b)
    assert err is None and get_header_info(hb_msg)["seq_num"] == 301
    hb_rmsg, err = decode_pfcp(hb_resp_b)
    assert err is None and get_header_info(hb_rmsg)["seq_num"] == 301

    # 4. Write to pcapng and verify tshark dissection
    pcap_file = tmp_path / "test_pfcp_codec.pcapng"
    writer = PcapNGWriter(pcap_file)
    from emu5g.common.trace import make_trace_event

    writer.write_event(
        make_trace_event(
            run_id="test",
            ts_sim_ms=0,
            src="SMF",
            dst="UPF",
            kind="msg",
            name="PFCP Session Establishment Request",
            proto="pfcp",
            iface="N4",
            raw_hex=sreq_b.hex(),
            l4={"src": "127.0.0.4:8805", "dst": "127.0.0.7:8805"},
        )
    )
    writer.write_event(
        make_trace_event(
            run_id="test",
            ts_sim_ms=10,
            src="UPF",
            dst="SMF",
            kind="msg",
            name="PFCP Session Establishment Response",
            proto="pfcp",
            iface="N4",
            raw_hex=sresp_b.hex(),
            l4={"src": "127.0.0.7:8805", "dst": "127.0.0.4:8805"},
        )
    )
    writer.close()

    # Assert tshark finds pfcp.msg_type == 50 and 0 malformed
    out = run_tshark(pcap_file, ["-Y", "pfcp.msg_type == 50"])
    assert "PFCP Session Establishment Request" in out

    out_malformed = run_tshark(pcap_file, ["-Y", "_ws.malformed"])
    assert out_malformed.strip() == ""


def test_2_pfcp_association_setup_e2e(tmp_path):
    """Test real SMF and UPF running over real UDP sockets performing Association Setup."""
    async def _run():
        pcap_file = tmp_path / "association.pcapng"
        writer = PcapNGWriter(pcap_file)

        upf = UpfN4Server(ip="127.0.0.7", port=8805, trace_callback=writer.write_event)
        smf = SmfN4Client(smf_ip="127.0.0.4", smf_port=8805, upf_ip="127.0.0.7", upf_port=8805, trace_callback=writer.write_event)

        await upf.start()
        await smf.start()

        try:
            ok = await smf.setup_association()
            assert ok is True
            assert smf.associated is True
            assert smf.upf_node_id == "127.0.0.7"
            assert "127.0.0.4" in upf.associated_nodes
            assert upf.associated_nodes["127.0.0.4"] == smf.recovery_time_stamp

            # Verify Recovery Time Stamp is in NTP format per TS 29.244 §8.2.27 (catches L8)
            assert smf.recovery_time_stamp > 2208988800, f"Recovery Time Stamp must be NTP timestamp (> 2208988800), got {smf.recovery_time_stamp}"
            assert abs(smf.recovery_time_stamp - (time.time() + 2208988800)) < 10
        finally:
            await smf.stop()
            await upf.stop()
            writer.close()

        out = run_tshark(pcap_file)
        assert "PFCP Association Setup Request" in out
        assert "PFCP Association Setup Response" in out

    asyncio.run(_run())


def test_3_pfcp_session_establishment_e2e(tmp_path):
    """Test real SMF and UPF establishing a PFCP session, verifying rules and PDR matching."""
    async def _run():
        pcap_file = tmp_path / "session_e2e.pcapng"
        writer = PcapNGWriter(pcap_file)

        upf = UpfN4Server(ip="127.0.0.7", port=8805, trace_callback=writer.write_event)
        smf = SmfN4Client(smf_ip="127.0.0.4", smf_port=8805, upf_ip="127.0.0.7", upf_port=8805, trace_callback=writer.write_event)

        sent_requests = []
        orig_send = smf._send
        smf._send = lambda payload, name: (sent_requests.append((name, payload)), orig_send(payload, name))[1]

        await upf.start()
        await smf.start()

        try:
            await smf.setup_association()
            session = await smf.establish_session(ue_ip="10.45.0.2", dnn="internet", qfi=1)

            # Assert returned session fields
            assert session["cp_seid"] == 1001
            assert session["up_seid"] == 2001
            assert session["allocated_teid"] == 5001
            assert session["ue_ip"] == "10.45.0.2"

            # Assert Session Establishment Request has SEID header == 0 per TS 29.244 §7.2.2.4.2 (catches L5)
            est_req_pkts = [p for n, p in sent_requests if "Establishment" in n]
            assert len(est_req_pkts) >= 1
            est_req_msg, _ = decode_pfcp(est_req_pkts[0])
            req_hdr = get_header_info(est_req_msg)
            assert req_hdr["seid"] == 0, f"Request header SEID must be 0 per §7.2.2.4.2, got 0x{req_hdr['seid']:x}"

            # Establish second session: verify unique UP SEID and TEID across sessions (catches L11, L12)
            session2 = await smf.establish_session(ue_ip="10.45.0.3", dnn="internet", qfi=1)
            assert session["up_seid"] != session2["up_seid"], f"UP SEID must be unique across sessions: {session['up_seid']} vs {session2['up_seid']}"
            assert session["allocated_teid"] != session2["allocated_teid"], f"TEID must be unique across sessions: {session['allocated_teid']} vs {session2['allocated_teid']}"

            # Assert UPF session context
            assert 2001 in upf.sessions
            upf_ctx: SessionContext = upf.sessions[2001]
            assert upf_ctx.cp_seid == 1001
            assert upf_ctx.cp_node_id == "127.0.0.4"
            assert len(upf_ctx.pdrs) == 2
            assert len(upf_ctx.fars) == 2
            assert len(upf_ctx.qers) == 1

            # Check UL PDR
            pdr1 = upf_ctx.pdrs[1]
            assert pdr1.precedence == 100
            assert pdr1.pdi.source_interface == INTERFACE_ACCESS
            assert pdr1.pdi.local_fteid_teid == 5001
            assert pdr1.pdi.local_fteid_ip == "127.0.0.7"
            assert pdr1.pdi.network_instance == "internet"
            assert pdr1.pdi.ue_ip == "10.45.0.2"
            assert pdr1.pdi.sd == 0
            assert pdr1.outer_header_removal == OUTER_HEADER_REMOVAL_GTPU_UDP_IPV4
            assert pdr1.far_id == 1
            assert pdr1.qer_id == 1

            # Check DL PDR
            pdr2 = upf_ctx.pdrs[2]
            assert pdr2.precedence == 100
            assert pdr2.pdi.source_interface == INTERFACE_CORE
            assert pdr2.pdi.ue_ip == "10.45.0.2"
            assert pdr2.pdi.sd == 1
            assert pdr2.far_id == 2
            assert pdr2.qer_id == 1

            # Check FARs
            far1 = upf_ctx.fars[1]
            assert far1.apply_action == APPLY_ACTION_FORW
            assert far1.forwarding_parameters.destination_interface == INTERFACE_CORE

            far2 = upf_ctx.fars[2]
            assert far2.apply_action == APPLY_ACTION_BUFF

            # Check QER
            qer1 = upf_ctx.qers[1]
            assert qer1.gate_status == (0, 0)
            assert qer1.mbr == (100_000_000, 100_000_000)
            assert qer1.qfi == 1

            # Test PDR matching in UPF session
            match_ul = upf_ctx.match_pdr(INTERFACE_ACCESS, teid=5001, ip_src="10.45.0.2")
            assert match_ul is not None and match_ul.pdr_id == 1

            match_dl = upf_ctx.match_pdr(INTERFACE_CORE, ip_dst="10.45.0.2")
            assert match_dl is not None and match_dl.pdr_id == 2

        finally:
            await smf.stop()
            await upf.stop()
            writer.close()

        out = run_tshark(pcap_file)
        assert "PFCP Session Establishment Request" in out
        assert "PFCP Session Establishment Response" in out
        out_malformed = run_tshark(pcap_file, ["-Y", "_ws.malformed"])
        assert out_malformed.strip() == ""

    asyncio.run(_run())


class UdpDropProxy(asyncio.DatagramProtocol):
    """UDP proxy that forwards between SMF and UPF, dropping initial responses to test retransmission."""

    def __init__(self, target_addr: tuple[str, int]) -> None:
        self.target_addr = target_addr
        self.client_addr: tuple[str, int] | None = None
        self.transport: asyncio.DatagramTransport | None = None
        self.drop_next_responses: int = 0
        self.dropped_count: int = 0

    def connection_made(self, transport: asyncio.BaseTransport) -> None:
        self.transport = transport  # type: ignore[assignment]

    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        if addr == self.target_addr:
            if self.drop_next_responses > 0:
                self.drop_next_responses -= 1
                self.dropped_count += 1
                return
            if self.client_addr and self.transport:
                self.transport.sendto(data, self.client_addr)
        else:
            self.client_addr = addr
            if self.transport:
                self.transport.sendto(data, self.target_addr)


def test_4_retransmission_and_duplicate_handling(tmp_path):
    """Test response drop simulation via UDP proxy, virtual clock retransmissions, and duplicate avoidance."""
    async def _run():
        pcap_file = tmp_path / "retrans.pcapng"
        writer = PcapNGWriter(pcap_file)

        clock = LocalClock()
        clock.on_tick(0)

        # Configure UPF on 127.0.0.7:8805
        upf = UpfN4Server(ip="127.0.0.7", port=8805, clock=clock, trace_callback=writer.write_event)
        await upf.start()

        # Start UDP drop proxy on 127.0.0.4:8806 forwarding to UPF 127.0.0.7:8805
        loop = asyncio.get_running_loop()
        proxy_transport, proxy = await loop.create_datagram_endpoint(
            lambda: UdpDropProxy(target_addr=("127.0.0.7", 8805)),
            local_addr=("127.0.0.4", 8806),
        )

        # Configure SMF on 127.0.0.4:8805 talking to proxy 127.0.0.4:8806 with virtual clock
        smf = SmfN4Client(
            smf_ip="127.0.0.4",
            smf_port=8805,
            upf_ip="127.0.0.4",
            upf_port=8806,
            clock=clock,
            t1_ms=100,
            n1=3,
            trace_callback=writer.write_event,
        )
        await smf.start()

        try:
            # Association with 1 dropped response
            proxy.drop_next_responses = 1
            assoc_task = asyncio.create_task(smf.setup_association())
            for _ in range(50):
                if proxy.dropped_count >= 1:
                    break
                await asyncio.sleep(0.01)
            assert proxy.dropped_count == 1
            assert not assoc_task.done()

            # Advance virtual clock past T1 (100 ms) to trigger retransmission
            clock.on_tick(clock.now_ms() + 100)
            ok = await asyncio.wait_for(assoc_task, timeout=2.0)
            assert ok is True
            assert smf.associated is True

            # Session establishment with 1 dropped response
            proxy.drop_next_responses = 1
            dropped_before = proxy.dropped_count
            sess_task = asyncio.create_task(smf.establish_session(ue_ip="10.45.0.2", dnn="internet", qfi=1))
            for _ in range(50):
                if proxy.dropped_count > dropped_before:
                    break
                await asyncio.sleep(0.01)
            assert proxy.dropped_count == dropped_before + 1
            assert not sess_task.done()

            # Advance virtual clock past T1 (100 ms) to trigger retransmission
            clock.on_tick(clock.now_ms() + 100)
            session = await asyncio.wait_for(sess_task, timeout=2.0)
            assert session["up_seid"] == 2001

            # Verify that despite retransmissions, only 1 session context was created
            assert len(upf.sessions) == 1
            assert 2001 in upf.sessions

        finally:
            await smf.stop()
            proxy_transport.close()
            await upf.stop()
            writer.close()

    asyncio.run(_run())


def test_5_security_pitfalls_and_edge_cases():
    """Test security constraints: unassociated rejection, unknown SEID, max PDR limit, and malformed packets."""
    async def _run():
        upf = UpfN4Server(ip="127.0.0.7", port=8805)
        smf = SmfN4Client(smf_ip="127.0.0.4", smf_port=8805, upf_ip="127.0.0.7", upf_port=8805)

        await upf.start()
        await smf.start()

        try:
            # 1. Establish session before association at client level
            with pytest.raises(RuntimeError, match="not established"):
                await smf.establish_session()

            # 2. Server rejects session request when peer is not associated
            smf.associated = True  # bypass client check to test server-side defense
            with pytest.raises(RuntimeError, match=f"cause: {CAUSE_NO_ESTABLISHED_PFCP_ASSOCIATION}"):
                await smf.establish_session()

            # 3. Truncated / malformed UDP packet handling
            raw_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            # 3 bytes only (invalid header)
            raw_sock.sendto(b"\x20\x01\x00", ("127.0.0.7", 8805))
            # Header claiming 50 bytes, but payload only 6 bytes
            raw_sock.sendto(b"\x20\x01\x00\x32\x00\x01", ("127.0.0.7", 8805))
            raw_sock.close()
            await asyncio.sleep(0.05)

            # 4. Association and session setup succeed after invalid packets
            smf.associated = False
            await smf.setup_association()
            sess = await smf.establish_session()
            assert len(upf.sessions) == 1

            # 5. Session message with unknown SEID -> replies with Cause 65 (catches L10)
            unknown_seid = 0xDEADBEEFCAFE
            loop = asyncio.get_running_loop()
            test_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            test_sock.bind(("127.0.0.4", 0))
            test_sock.setblocking(False)

            # Build a Session Modification Request (type 52) with unknown SEID
            mod_req = bytearray(encode_session_establishment_request(
                seq_num=999,
                seid=unknown_seid,
                node_id="127.0.0.4",
                cp_fseid=(1001, "127.0.0.4"),
                pdr_list=[],
                far_list=[],
                qer_list=[],
            ))
            mod_req[1] = 52  # PFCP_SESSION_MODIFICATION_REQ
            test_sock.sendto(bytes(mod_req), ("127.0.0.7", 8805))
            resp_data = await asyncio.wait_for(loop.sock_recv(test_sock, 4096), timeout=1.0)
            test_sock.close()

            resp_msg, _ = decode_pfcp(resp_data)
            assert resp_msg is not None
            resp_hdr = get_header_info(resp_msg)
            assert resp_hdr["msg_type"] == 53  # Session Modification Response
            resp_ies = get_ies(resp_msg)
            cause_val = [i["data"].get_val() for i in resp_ies if i["type"] == 19][0]
            assert cause_val == CAUSE_SESSION_CONTEXT_NOT_FOUND, f"Expected Cause 65 for unknown SEID, got {cause_val}"

            # 6. Test Max PDR Limit in SessionContext
            ctx = upf.sessions[sess["up_seid"]]
            for i in range(len(ctx.pdrs) + 1, MAX_PDRS_PER_SESSION + 1):
                ctx.add_pdr(PDR(pdr_id=i, precedence=200, pdi=PDI()))
            assert len(ctx.pdrs) == MAX_PDRS_PER_SESSION

            # Adding one more PDR must raise ValueError
            with pytest.raises(ValueError, match="Maximum PDR limit"):
                ctx.add_pdr(PDR(pdr_id=999, precedence=200, pdi=PDI()))

            # 7. Datagram longer than header length (extra trailing bytes) -> dropped, no session created (catches L20)
            sessions_count = len(upf.sessions)
            extra_bytes_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            extra_bytes_sock.bind(("127.0.0.4", 0))
            bad_datagram = encode_session_establishment_request(
                seq_num=7777,
                seid=0,
                node_id="127.0.0.4",
                cp_fseid=(7001, "127.0.0.4"),
                pdr_list=[],
                far_list=[],
                qer_list=[],
            ) + b"\x00" * 8
            extra_bytes_sock.sendto(bad_datagram, ("127.0.0.7", 8805))
            extra_bytes_sock.close()
            await asyncio.sleep(0.05)
            assert len(upf.sessions) == sessions_count

        finally:
            await smf.stop()
            await upf.stop()

    asyncio.run(_run())


def test_6_id_allocator_allocation_and_release_on_reassociation_and_deletion():
    """Test that UP SEID and TEID are managed by IdAllocator and released properly."""
    async def _run():
        upf = UpfN4Server(ip="127.0.0.7", port=8805)
        smf = SmfN4Client(smf_ip="127.0.0.4", smf_port=8805, upf_ip="127.0.0.7", upf_port=8805)

        await upf.start()
        await smf.start()

        try:
            ok = await smf.setup_association()
            assert ok is True

            # 1. Establish session 1
            s1 = await smf.establish_session(ue_ip="10.45.0.2")
            seid1 = s1["up_seid"]
            teid1 = s1["allocated_teid"]

            # Must be allocated in IdAllocator
            assert upf.up_seid_allocator.is_allocated(seid1)
            assert upf.teid_allocator.is_allocated(teid1)

            # 2. Establish session 2
            s2 = await smf.establish_session(ue_ip="10.45.0.3")
            seid2 = s2["up_seid"]
            teid2 = s2["allocated_teid"]

            assert seid1 != seid2
            assert teid1 != teid2
            assert upf.up_seid_allocator.is_allocated(seid2)
            assert upf.teid_allocator.is_allocated(teid2)
            assert len(upf.sessions) == 2

            # 3. Peer re-associates with new Recovery Time Stamp -> old sessions cleared and IDs released
            new_rts = unix_to_ntp(time.time() + 10)
            smf.recovery_time_stamp = new_rts
            ok2 = await smf.setup_association()
            assert ok2 is True

            assert len(upf.sessions) == 0
            assert not upf.up_seid_allocator.is_allocated(seid1)
            assert not upf.up_seid_allocator.is_allocated(seid2)
            assert not upf.teid_allocator.is_allocated(teid1)
            assert not upf.teid_allocator.is_allocated(teid2)

            # 4. Establish new session after re-association
            s3 = await smf.establish_session(ue_ip="10.45.0.4")
            seid3 = s3["up_seid"]
            teid3 = s3["allocated_teid"]
            assert upf.up_seid_allocator.is_allocated(seid3)
            assert upf.teid_allocator.is_allocated(teid3)
            assert len(upf.sessions) == 1

            # 5. Send Session Deletion Request for session 3
            del_req = bytearray(encode_session_establishment_request(
                seq_num=888,
                seid=seid3,
                node_id="127.0.0.4",
                cp_fseid=(3001, "127.0.0.4"),
                pdr_list=[],
                far_list=[],
                qer_list=[],
            ))
            del_req[1] = 54  # PFCP_SESSION_DELETION_REQ
            loop = asyncio.get_running_loop()
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.bind(("127.0.0.4", 0))
            sock.setblocking(False)
            sock.sendto(bytes(del_req), ("127.0.0.7", 8805))
            resp_b = await asyncio.wait_for(loop.sock_recv(sock, 4096), timeout=1.0)
            sock.close()

            resp_msg, _ = decode_pfcp(resp_b)
            hdr = get_header_info(resp_msg)
            assert hdr["msg_type"] == 55  # PFCP_SESSION_DELETION_RESP
            assert len(upf.sessions) == 0
            assert not upf.up_seid_allocator.is_allocated(seid3)
            assert not upf.teid_allocator.is_allocated(teid3)

        finally:
            await smf.stop()
            await upf.stop()

    asyncio.run(_run())


def test_7_default_smf_t1_virtual_clock_cache_retention_p230():
    """Test SMF with default T1=3000ms / N1=3 and UPF response cache retention under virtual clock."""
    async def _run():
        clock = LocalClock()
        clock.on_tick(0)

        upf = UpfN4Server(ip="127.0.0.7", port=8805, clock=clock)
        await upf.start()

        # UDP proxy on 127.0.0.4:8807 -> UPF 127.0.0.7:8805
        loop = asyncio.get_running_loop()
        proxy_transport, proxy = await loop.create_datagram_endpoint(
            lambda: UdpDropProxy(target_addr=("127.0.0.7", 8805)),
            local_addr=("127.0.0.4", 8807),
        )

        # SMF with default T1 (3000 ms) and N1 (3)
        smf = SmfN4Client(
            smf_ip="127.0.0.4",
            smf_port=8805,
            upf_ip="127.0.0.4",
            upf_port=8807,
            clock=clock,
            t1_ms=3000,
            n1=3,
        )
        await smf.start()

        try:
            ok = await smf.setup_association()
            assert ok is True

            # Drop the 1st Session Establishment response
            proxy.drop_next_responses = 1
            dropped_before = proxy.dropped_count
            sess_task = asyncio.create_task(smf.establish_session(ue_ip="10.45.0.2"))

            for _ in range(50):
                if proxy.dropped_count > dropped_before:
                    break
                await asyncio.sleep(0.01)
            assert proxy.dropped_count == dropped_before + 1
            assert not sess_task.done()

            # Advance virtual clock past default T1 (3000 ms) to trigger retransmission
            clock.on_tick(clock.now_ms() + 3000)
            session = await asyncio.wait_for(sess_task, timeout=2.0)
            assert session["up_seid"] == 2001

            # Exactly 1 session context created (P230 requirement)
            assert len(upf.sessions) == 1
            assert 2001 in upf.sessions

            # Advance virtual clock past cache_timeout_ms (15000 ms)
            clock.on_tick(clock.now_ms() + 16000)
            upf._purge_expired_cache(clock.now_ms())
            assert len(upf.retrans_cache) == 0

        finally:
            await smf.stop()
            proxy_transport.close()
            await upf.stop()

    asyncio.run(_run())
