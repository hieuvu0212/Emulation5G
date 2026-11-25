"""Task 1 (Story 3): End-to-End PDU Session, GTP-U and Real Data Network (DN) integration.

Verifies:
1. Registration over real socket stack (UE - AirProcess - gNB - NGAP/TCP - AMF - HTTP/SBI - AUSF/UDM).
2. PDU Session Establishment over real stack (UE NAS SM - AMF - SMF - PFCP/UDP - UPF).
3. DRB1 setup via real RRCReconfiguration and NGAP PDUSessionResourceSetupResponse.
4. Data Network responder (127.0.0.8:2153) on N6 interface: UPF decapsulates GTP-U
   and forwards raw IPv4 out N6 to DN; DN responds with ICMP Echo Reply; UPF forwards over N3.
5. 10/10 Ping reliability: UE receives all 10 echo replies with matching sequence numbers over AirProcess.
6. PDU Session Release and clean teardown via NAS.
7. Wireshark/tshark validation on collector pcapng (NGAP, PFCP, GTP-U, ICMP 0 malformed).
"""

import asyncio
import os
import shutil
import socket
import subprocess
import time
from typing import Any, Dict, List, Optional
import pytest

from emu5g.amf.n2 import AMF_DEFAULT_IP, AMF_DEFAULT_PORT, AmfN2Server
from emu5g.amf.pdu import AmfPduController
from emu5g.ausf.ue_auth import AUSF_DEFAULT_IP, AUSF_DEFAULT_PORT, AusfServer
from emu5g.collector.pcapng import PcapNGWriter
from emu5g.common.simclock import LocalClock
from emu5g.dn.responder import DN_DEFAULT_IP, DN_DEFAULT_PORT, DataNetworkResponder
from emu5g.gnb.n2 import GnbN2Client
from emu5g.gnb.n3 import GnbN3Client
from emu5g.gnb.pdu import GnbPduController
from emu5g.gnb.rrc_conn import GnbRrcConnController
from emu5g.radio.air import AirClient, AirProcess
from emu5g.smf.ip_pool import IpPool
from emu5g.smf.n4 import SmfN4Client
from emu5g.smf.sbi import SmfServer
from emu5g.udm.ueau import UDM_DEFAULT_IP, UDM_DEFAULT_PORT, UdmServer
from emu5g.ue.ip import ICMP_TYPE_ECHO_REPLY
from emu5g.ue.pdu import UePduManager
from emu5g.ue.rrc_conn import STATE_RRC_CONNECTED, UeRrcConnController
from emu5g.ue.usim import Usim
from emu5g.upf.n3 import UpfN3Server
from emu5g.upf.n4 import UpfN4Server

TSHARK = os.environ.get("TSHARK") or shutil.which("tshark") or r"D:\Tools\Wireshark\tshark.exe"


def test_story3_e2e_real_data_network_ping(tmp_path):
    """E2E Test: Registration -> PDU Session via NAS -> DRB1 -> Ping 10/10 via real DN -> Release."""
    async def _test():
        clock = LocalClock()
        pcapng_path = str(tmp_path / "story3_real_stack.pcapng")
        writer = PcapNGWriter(pcapng_path)

        def _on_trace(event: Dict[str, Any]) -> None:
            writer.write_event(event)

        # 1. Start Core NFs
        udm = UdmServer(host=UDM_DEFAULT_IP, port=UDM_DEFAULT_PORT, subscribers_path="data/subscribers.yaml")
        await udm.start()

        ausf = AusfServer(host=AUSF_DEFAULT_IP, port=AUSF_DEFAULT_PORT, udm_url=f"http://{UDM_DEFAULT_IP}:{UDM_DEFAULT_PORT}")
        await ausf.start()

        amf = AmfN2Server(
            ip=AMF_DEFAULT_IP,
            port=AMF_DEFAULT_PORT,
            clock=clock,
            ausf_url=f"http://{AUSF_DEFAULT_IP}:{AUSF_DEFAULT_PORT}",
            trace_callback=_on_trace,
            auto_smc=True,
            auto_ics=True,
            auto_accept=True,
        )
        await amf.start()

        # 2. Start UPF and SMF
        upf_n4 = UpfN4Server(ip="127.0.0.7", port=8805, clock=clock, trace_callback=_on_trace)
        await upf_n4.start()

        dn = DataNetworkResponder(ip=DN_DEFAULT_IP, port=DN_DEFAULT_PORT, trace_callback=_on_trace)
        await dn.start()

        upf_n3 = UpfN3Server(
            ip="127.0.0.7",
            port=2152,
            n6_port=2154,
            dn_ip=DN_DEFAULT_IP,
            dn_port=DN_DEFAULT_PORT,
            upf_n4=upf_n4,
            clock=clock,
            trace_callback=_on_trace,
        )
        await upf_n3.start()

        smf_n4 = SmfN4Client(smf_ip="127.0.0.4", smf_port=8805, upf_ip="127.0.0.7", upf_port=8805, clock=clock, trace_callback=_on_trace)
        await smf_n4.start()

        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.4", 0))
            smf_port = s.getsockname()[1]
        ip_pool = IpPool(network="10.45.0.0/16")
        amf_pdu = AmfPduController(n2_server=amf, smf_url=f"http://127.0.0.4:{smf_port}", trace_callback=_on_trace, host="127.0.0.5", port=0)
        await amf_pdu.start()
        amf.pdu_controller = amf_pdu

        smf = SmfServer(host="127.0.0.4", port=smf_port, ip_pool=ip_pool, n4_client=smf_n4, amf_url=amf_pdu.url, trace_callback=_on_trace)
        await smf.start()

        # 3. Start Air Process & gNodeB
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
            trace_callback=_on_trace,
        )
        assert await gnb_n2.setup() is True

        gnb_air = AirClient(entity_id="gnb1", entity_type="gnb", air_port=air_port, pci=1, local_clock=clock)
        gnb_air.connect()

        gnb_rrc = GnbRrcConnController(
            cell_id="gnb1",
            clock=clock,
            pci=1,
            trace_callback=_on_trace,
            n2_client=gnb_n2,
            air_client=gnb_air,
            require_ciphering=True,
            auto_capability_enquiry=True,
        )

        gnb_pdu = GnbPduController(n2_client=gnb_n2, rrc_conn=gnb_rrc, gnb_ip="127.0.0.2", clock=clock, trace_callback=_on_trace)
        gnb_n3 = GnbN3Client(gnb_ip="127.0.0.2", port=2152, gnb_pdu=gnb_pdu, clock=clock, trace_callback=_on_trace)
        await gnb_n3.start()
        gnb_pdu.n3_client = gnb_n3
        gnb_rrc.pdu_controller = gnb_pdu

        # 4. Connect UE
        ue_air = AirClient(entity_id="ue1", entity_type="ue", air_port=air_port, pci=1, local_clock=clock)
        ue_air.connect()
        usim = Usim(supi="imsi-001010000000001", subscribers_path="data/subscribers.yaml")
        ue_rrc = UeRrcConnController(
            ue_id="ue1",
            clock=clock,
            pci=1,
            usim=usim,
            air_client=ue_air,
            trace_callback=_on_trace,
            require_ciphering=True,
        )
        ue_pdu = UePduManager(ue_rrc=ue_rrc, ue_nas=ue_rrc.nas, clock=clock, trace_callback=_on_trace)

        try:
            # 5. Execute 5GS Registration
            ue_rrc.start_connection(preamble_index=15)
            # Wait for registration complete on both UE and AMF
            for _ in range(200):
                amf_ctx = list(amf.ue_contexts.values())[0] if amf.ue_contexts else None
                if (
                    ue_rrc.state == STATE_RRC_CONNECTED
                    and ue_rrc.fgmm_state == "5GMM-REGISTERED"
                    and amf_ctx
                    and getattr(amf_ctx, "state", None) == "5GMM-REGISTERED"
                ):
                    break
                await asyncio.sleep(0.02)
                clock.advance_by(2)

            assert ue_rrc.state == STATE_RRC_CONNECTED
            assert ue_rrc.fgmm_state == "5GMM-REGISTERED"

            # 6. PDU Session Establishment via Real NAS over Air
            pdu_id = 1
            ue_pdu.initiate_establishment(pdu_session_id=pdu_id, dnn="internet")

            # Adaptive wait for PDU session activation and dynamic IP allocation
            for _ in range(200):
                if pdu_id in ue_pdu.sessions and ue_pdu.sessions[pdu_id].state == "ACTIVE" and ue_pdu.sessions[pdu_id].ue_ip:
                    break
                await asyncio.sleep(0.02)
                clock.advance_by(20)

            assert pdu_id in ue_pdu.sessions, "PDU Session not found in UE manager"
            assert ue_pdu.sessions[pdu_id].state == "ACTIVE", "PDU Session must be ACTIVE"
            allocated_ip = ue_pdu.sessions[pdu_id].ue_ip
            assert allocated_ip is not None and allocated_ip.startswith("10.45."), f"Invalid allocated IP: {allocated_ip}"

            c_rnti = ue_rrc.c_rnti
            assert c_rnti in gnb_pdu.tunnels, f"gNB must have active tunnels for C-RNTI 0x{c_rnti:04x}"
            assert pdu_id in gnb_pdu.tunnels[c_rnti], f"Tunnel for PDU ID {pdu_id} must exist in gNB"
            tun = gnb_pdu.tunnels[c_rnti][pdu_id]
            assert tun["dl_teid"] > 0, "gNB DL TEID must be non-zero"
            assert tun["ul_teid"] > 0, "UPF UL TEID must be non-zero"

            # 7. Ping 10/10 to Data Network Responder (DN) via AirProcess & N6
            # Ensure DL FAR is fully established on UPF by SMF before sending user plane packets
            for _ in range(50):
                smf_sess = list(smf.sessions.values())[0] if smf.sessions else None
                if smf_sess and (getattr(smf_sess, "gnb_teid_dl", None) or 0) > 0:
                    break
                await asyncio.sleep(0.02)
                clock.advance_by(20)

            num_pings = 10
            for seq_i in range(1, num_pings + 1):
                ue_pdu.send_ping(
                    pdu_session_id=pdu_id,
                    dst_ip=DN_DEFAULT_IP,
                    ident=2026,
                    seq=seq_i,
                    payload=f"PingSeq-{seq_i}".encode(),
                )
                await asyncio.sleep(0.02)
                clock.advance_by(20)

            # Adaptive wait for all 10 replies from DN over AirProcess
            for _ in range(100):
                if len(ue_pdu.received_pings) >= num_pings:
                    break
                await asyncio.sleep(0.02)
                clock.advance_by(20)

            assert len(ue_pdu.received_pings) == num_pings, f"Expected {num_pings} replies from DN, got {len(ue_pdu.received_pings)}"
            assert len(dn.received_packets) == num_pings, f"DN must have received {num_pings} packets"
            assert len(dn.sent_packets) == num_pings, f"DN must have replied to {num_pings} packets"

            for idx, rep in enumerate(ue_pdu.received_pings):
                expected_seq = idx + 1
                assert rep["icmp"]["seq"] == expected_seq
                assert rep["icmp"]["ident"] == 2026
                assert rep["icmp"]["payload"] == f"PingSeq-{expected_seq}".encode()
                assert rep["icmp"]["type"] == ICMP_TYPE_ECHO_REPLY
                assert rep["ip"]["src_ip"] == DN_DEFAULT_IP
                assert rep["ip"]["dst_ip"] == allocated_ip

            # 8. PDU Session Release via NAS
            ue_pdu.initiate_release(pdu_session_id=pdu_id)
            for _ in range(100):
                if ue_pdu.sessions[pdu_id].state == "RELEASED":
                    break
                await asyncio.sleep(0.02)
                clock.advance_by(20)

            assert ue_pdu.sessions[pdu_id].state == "RELEASED", "PDU session must be RELEASED"

        finally:
            gnb_rrc.stop()
            ue_rrc.stop()
            ue_air.close()
            gnb_air.close()
            air_proc.stop()
            await gnb_n3.stop()
            await gnb_n2.disconnect()
            await amf_pdu.stop()
            await amf.stop()
            await smf.stop()
            await smf_n4.stop()
            await upf_n3.stop()
            await dn.stop()
            await upf_n4.stop()
            await ausf.stop()
            await udm.stop()
            clock.close()
            writer.close()
            await asyncio.sleep(0.1)

        return pcapng_path

    pcapng_path = asyncio.run(asyncio.wait_for(_test(), timeout=30.0))

    # 9. Verify with tshark (strictly asserted, never bypassed)
    assert os.path.exists(TSHARK), f"tshark not found at {TSHARK}"
    assert os.path.exists(pcapng_path), f"PCAPNG not found at {pcapng_path}"

    r_mal = subprocess.run([TSHARK, "-n", "-r", pcapng_path, "-Y", "_ws.malformed"], capture_output=True, text=True)
    assert not r_mal.stdout.strip(), f"Found malformed packets in tshark: {r_mal.stdout}"

    r_ngap = subprocess.run([TSHARK, "-n", "-r", pcapng_path, "-Y", "ngap"], capture_output=True, text=True)
    assert len(r_ngap.stdout.strip().splitlines()) >= 4, f"Expected NGAP packets, got: {r_ngap.stdout}"

    r_pfcp = subprocess.run([TSHARK, "-n", "-r", pcapng_path, "-Y", "pfcp"], capture_output=True, text=True)
    assert len(r_pfcp.stdout.strip().splitlines()) >= 2, f"Expected PFCP packets, got: {r_pfcp.stdout}"

    r_gtp = subprocess.run([TSHARK, "-n", "-r", pcapng_path, "-Y", "gtp"], capture_output=True, text=True)
    assert len(r_gtp.stdout.strip().splitlines()) >= 20, f"Expected at least 20 GTP-U packets (10 UL + 10 DL), got: {r_gtp.stdout}"

    r_icmp = subprocess.run([TSHARK, "-n", "-r", pcapng_path, "-Y", "icmp"], capture_output=True, text=True)
    assert len(r_icmp.stdout.strip().splitlines()) >= 20, f"Expected at least 20 ICMP packets (10 req + 10 rep), got: {r_icmp.stdout}"

    # Assert individual messages in chronological order via tshark
    r_pdu_req = subprocess.run(
        [TSHARK, "-n", "-r", pcapng_path, "-Y", "nas_5gs.sm.message_type == 0xc1", "-T", "fields", "-e", "frame.number"],
        capture_output=True, text=True,
    )
    frames_pdu_req = [int(f.strip()) for f in r_pdu_req.stdout.strip().splitlines() if f.strip()]
    assert len(frames_pdu_req) >= 1, f"Missing PDU Session Establishment Request on pcap: {r_pdu_req.stderr}"

    r_pfcp_est_req = subprocess.run(
        [TSHARK, "-n", "-r", pcapng_path, "-Y", "pfcp.msg_type == 50", "-T", "fields", "-e", "frame.number"],
        capture_output=True, text=True,
    )
    frames_pfcp_est_req = [int(f.strip()) for f in r_pfcp_est_req.stdout.strip().splitlines() if f.strip()]
    assert len(frames_pfcp_est_req) >= 1, f"Missing PFCP Session Establishment Request (msg_type 50) on pcap: {r_pfcp_est_req.stderr}"

    r_pfcp_est_resp = subprocess.run(
        [TSHARK, "-n", "-r", pcapng_path, "-Y", "pfcp.msg_type == 51", "-T", "fields", "-e", "frame.number"],
        capture_output=True, text=True,
    )
    frames_pfcp_est_resp = [int(f.strip()) for f in r_pfcp_est_resp.stdout.strip().splitlines() if f.strip()]
    assert len(frames_pfcp_est_resp) >= 1, f"Missing PFCP Session Establishment Response (msg_type 51) on pcap: {r_pfcp_est_resp.stderr}"

    r_ngap_setup = subprocess.run(
        [TSHARK, "-n", "-r", pcapng_path, "-Y", "ngap.procedureCode == 29", "-T", "fields", "-e", "frame.number"],
        capture_output=True, text=True,
    )
    frames_ngap_setup = [int(f.strip()) for f in r_ngap_setup.stdout.strip().splitlines() if f.strip()]
    assert len(frames_ngap_setup) >= 1, f"Missing NGAP PDUSessionResourceSetup on pcap: {r_ngap_setup.stderr}"

    r_pdu_acc = subprocess.run(
        [TSHARK, "-n", "-r", pcapng_path, "-Y", "nas_5gs.sm.message_type == 0xc2", "-T", "fields", "-e", "frame.number"],
        capture_output=True, text=True,
    )
    frames_pdu_acc = [int(f.strip()) for f in r_pdu_acc.stdout.strip().splitlines() if f.strip()]
    assert len(frames_pdu_acc) >= 1, f"Missing PDU Session Establishment Accept on pcap: {r_pdu_acc.stderr}"

    # Strict chronological order check: Request -> PFCP Req -> PFCP Resp -> NGAP Setup -> Accept
    assert frames_pdu_req[0] < frames_pfcp_est_req[0] < frames_pfcp_est_resp[0] < frames_ngap_setup[0] < frames_pdu_acc[0], (
        f"Out of order signaling: PDU Req frame {frames_pdu_req[0]}, "
        f"PFCP Est Req frame {frames_pfcp_est_req[0]}, PFCP Est Resp frame {frames_pfcp_est_resp[0]}, "
        f"NGAP Setup frame {frames_ngap_setup[0]}, PDU Acc frame {frames_pdu_acc[0]}"
    )
