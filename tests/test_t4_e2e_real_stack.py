"""Task 2 (Story 4): End-to-End IDLE/INACTIVE, Paging via N2, Service Request, and Continued Ping.

Verifies:
1. Registration & PDU session establishment over real socket stack.
2. Initial user-plane ping to Data Network.
3. RRC connection release to RRC_IDLE via real RRCRelease message over AirProcess and N2 UEContextRelease.
4. Downlink data arriving at UPF triggers buffering and Downlink Data Notification -> AMF Paging over N2.
5. gNodeB sends RRC PCCH Paging over AirProcess matching UE 5G-S-TMSI.
6. UE initiates Service Request (mt-Access) over AirProcess -> InitialContextSetup -> DRB1 re-establishment.
7. User plane ping resumes successfully ("ping tiếp được").
8. Wireshark/tshark validates NGAP Paging, InitialUEMessage (Service Request), and user traffic.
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
from emu5g.ue.ip import ICMP_TYPE_ECHO_REPLY, build_ipv4_packet, build_icmp_echo_request
from emu5g.ue.pdu import UePduManager
from emu5g.ue.rrc_conn import STATE_RRC_CONNECTED, STATE_RRC_IDLE, UeRrcConnController
from emu5g.ue.usim import Usim
from emu5g.upf.n3 import UpfN3Server
from emu5g.upf.n4 import UpfN4Server

TSHARK = os.environ.get("TSHARK") or shutil.which("tshark") or r"D:\Tools\Wireshark\tshark.exe"


def test_story4_e2e_idle_paging_service_request_ping(tmp_path):
    """E2E Test: Connected -> RRCRelease (IDLE) -> DL Data -> Paging -> Service Request -> Ping Resumed."""
    async def _test():
        clock = LocalClock()
        pcapng_path = str(tmp_path / "story4_real_stack.pcapng")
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

        # 2. Start UPF, SMF & DN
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

        smf_n4 = SmfN4Client(smf_ip="127.0.0.4", smf_port=8805, upf_ip="127.0.0.7", upf_port=8805, clock=clock)
        await smf_n4.start()
        await smf_n4.setup_association()

        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.4", 0))
            smf_port = s.getsockname()[1]
        ip_pool = IpPool(network="10.45.0.0/16")
        smf = SmfServer(host="127.0.0.4", port=smf_port, ip_pool=ip_pool, n4_client=smf_n4, trace_callback=_on_trace)
        await smf.start()

        amf_pdu = AmfPduController(n2_server=amf, smf_url=f"http://127.0.0.4:{smf_port}", trace_callback=_on_trace)
        amf.pdu_controller = amf_pdu
        smf.amf_callback = amf_pdu.handle_n1_n2_message_transfer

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
            inactivity_timeout_s=1.0,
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
            # 5. Execute Registration
            ue_rrc.start_connection(preamble_index=16)
            for _ in range(400):
                amf_ctx = list(amf.ue_contexts.values())[0] if amf.ue_contexts else None
                if (
                    ue_rrc.state == STATE_RRC_CONNECTED
                    and ue_rrc.fgmm_state == "5GMM-REGISTERED"
                    and amf_ctx
                    and getattr(amf_ctx, "state", None) == "5GMM-REGISTERED"
                ):
                    break
                await asyncio.sleep(0.02)
                if not air_proc.has_messages_in_flight():
                    clock.advance_by(5)

            assert ue_rrc.state == STATE_RRC_CONNECTED
            assert ue_rrc.fgmm_state == "5GMM-REGISTERED"
            c_rnti = ue_rrc.c_rnti

            # 6. PDU Session Establishment via Real NAS over Air
            pdu_id = 1
            ue_pdu.initiate_establishment(pdu_session_id=pdu_id, dnn="internet")
            for _ in range(200):
                if pdu_id in ue_pdu.sessions and ue_pdu.sessions[pdu_id].state == "ACTIVE" and ue_pdu.sessions[pdu_id].ue_ip:
                    break
                await asyncio.sleep(0.02)
                clock.advance_by(20)

            assert pdu_id in ue_pdu.sessions and ue_pdu.sessions[pdu_id].state == "ACTIVE"
            allocated_ip = ue_pdu.sessions[pdu_id].ue_ip
            assert allocated_ip is not None and allocated_ip.startswith("10.45.")

            # Wait for SMF to complete DL FAR update on UPF
            for _ in range(50):
                smf_sess = list(smf.sessions.values())[0] if smf.sessions else None
                if smf_sess and (getattr(smf_sess, "gnb_teid_dl", None) or 0) > 0:
                    break
                await asyncio.sleep(0.02)
                clock.advance_by(20)

            # Initial Ping to Data Network over AirProcess
            ue_pdu.send_ping(pdu_session_id=pdu_id, dst_ip=DN_DEFAULT_IP, ident=1, seq=1, payload=b"pre-idle")
            for _ in range(50):
                if len(ue_pdu.received_pings) >= 1:
                    break
                await asyncio.sleep(0.02)
                clock.advance_by(20)

            assert len(ue_pdu.received_pings) == 1
            assert ue_pdu.received_pings[0]["icmp"]["payload"] == b"pre-idle"

            # 7. Release RRC to RRC_IDLE via gNB inactivity timer expiry over virtual clock
            for _ in range(150):
                amf_ctx = list(amf.ue_contexts.values())[0] if amf.ue_contexts else None
                if ue_rrc.state == STATE_RRC_IDLE and amf_ctx and getattr(amf_ctx, "cm_state", None) == "CM-IDLE":
                    break
                await asyncio.sleep(0.01)
                clock.advance_by(20)

            assert ue_rrc.state == STATE_RRC_IDLE
            assert ue_rrc.c_rnti is None, "C-RNTI must be cleared in RRC_IDLE"
            amf_ctx = list(amf.ue_contexts.values())[0]
            assert amf_ctx.cm_state == "CM-IDLE", "AMF context must transition to CM-IDLE naturally"

            # Wait for SMF to mark UP connection deactivated
            for _ in range(50):
                smf_sess = list(smf.sessions.values())[0] if smf.sessions else None
                if smf_sess and getattr(smf_sess, "up_cnx_state", None) == "DEACTIVATED":
                    break
                await asyncio.sleep(0.01)
                clock.advance_by(20)

            # 8. Downlink Data arrives at UPF N6 -> buffers -> SessionReport -> Paging -> Service Request
            icmp_req = build_icmp_echo_request(ident=42, seq=1, payload=b"dl-paging-trigger")
            dl_ip_pkt = build_ipv4_packet(src_ip=DN_DEFAULT_IP, dst_ip=allocated_ip, proto=1, payload=icmp_req)
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s_n6:
                s_n6.sendto(dl_ip_pkt, ("127.0.0.7", 2154))

            # 9. Wait for Paging -> RACH -> Service Request -> RRC_CONNECTED & CM-CONNECTED
            for _ in range(400):
                amf_ctx = list(amf.ue_contexts.values())[0] if amf.ue_contexts else None
                if (
                    ue_rrc.state == STATE_RRC_CONNECTED
                    and amf_ctx
                    and getattr(amf_ctx, "cm_state", None) == "CM-CONNECTED"
                    and getattr(amf_ctx, "state", None) == "5GMM-REGISTERED"
                ):
                    break
                await asyncio.sleep(0.02)
                if not air_proc.has_messages_in_flight():
                    clock.advance_by(5)

            assert ue_rrc.state == STATE_RRC_CONNECTED, "UE must re-enter RRC_CONNECTED"
            assert amf_ctx.cm_state == "CM-CONNECTED", "AMF must re-enter CM-CONNECTED"
            new_c_rnti = ue_rrc.c_rnti
            assert new_c_rnti is not None

            # 10. Ping resumes successfully ("ping tiếp được")
            for _ in range(50):
                smf_sess = list(smf.sessions.values())[0] if smf.sessions else None
                if smf_sess and (getattr(smf_sess, "gnb_teid_dl", None) or 0) > 0 and getattr(smf_sess, "up_cnx_state", None) == "ACTIVATED":
                    break
                await asyncio.sleep(0.01)
                clock.advance_by(20)

            # Assert UE received the buffered DL packet that triggered paging
            for _ in range(50):
                if any(p.get("icmp", {}).get("payload") == b"dl-paging-trigger" for p in ue_pdu.received_pings):
                    break
                await asyncio.sleep(0.01)
                clock.advance_by(20)

            dl_paging_pings = [p for p in ue_pdu.received_pings if p.get("icmp", {}).get("payload") == b"dl-paging-trigger"]
            assert len(dl_paging_pings) == 1, f"UE must receive buffered 'dl-paging-trigger' packet! Received: {ue_pdu.received_pings}"

            # Send ping 2 to confirm user plane connectivity
            ue_pdu.send_ping(pdu_session_id=pdu_id, dst_ip=DN_DEFAULT_IP, ident=2, seq=2, payload=b"post-paging")
            for _ in range(100):
                if any(p["icmp"]["payload"] == b"post-paging" for p in ue_pdu.received_pings):
                    break
                await asyncio.sleep(0.01)
                clock.advance_by(20)

            post_replies = [p for p in ue_pdu.received_pings if p["icmp"]["payload"] == b"post-paging"]
            assert len(post_replies) == 1, "Ping must succeed after Service Request"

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

        return pcapng_path

    pcapng_path = asyncio.run(asyncio.wait_for(_test(), timeout=30.0))

    # 11. Tshark validation
    assert os.path.exists(TSHARK), f"tshark not found at {TSHARK}"
    assert os.path.exists(pcapng_path), f"PCAPNG not found at {pcapng_path}"

    r_mal = subprocess.run([TSHARK, "-n", "-r", pcapng_path, "-Y", "_ws.malformed"], capture_output=True, text=True)
    assert not r_mal.stdout.strip(), f"Found malformed packets in tshark: {r_mal.stdout}"

    res = subprocess.run(
        [TSHARK, "-n", "-r", pcapng_path, "-Y", "ngap || gtp || icmp", "-T", "fields", "-e", "frame.number", "-e", "_ws.col.Protocol", "-e", "_ws.col.Info"],
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0
    lines = res.stdout.strip().splitlines()
    assert len(lines) >= 8, f"Expected at least 8 packets on wire, got: {res.stdout}"

    # Assert individual messages in chronological order via tshark:
    # 1. PFCP Session Report (UPF -> SMF)
    r_pfcp_rep = subprocess.run(
        [TSHARK, "-n", "-r", pcapng_path, "-Y", "pfcp.msg_type == 56 || pfcp.msg_type == 57", "-T", "fields", "-e", "frame.number"],
        capture_output=True, text=True,
    )
    frames_pfcp_rep = [int(f.strip()) for f in r_pfcp_rep.stdout.strip().splitlines() if f.strip()]
    assert len(frames_pfcp_rep) >= 1, f"Missing PFCP Session Report on pcap: {r_pfcp_rep.stderr}"

    # 2. NGAP Paging (AMF -> gNB)
    r_ngap_paging = subprocess.run(
        [TSHARK, "-n", "-r", pcapng_path, "-Y", "ngap.procedureCode == 24", "-T", "fields", "-e", "frame.number"],
        capture_output=True, text=True,
    )
    frames_ngap_paging = [int(f.strip()) for f in r_ngap_paging.stdout.strip().splitlines() if f.strip()]
    assert len(frames_ngap_paging) >= 1, f"Missing NGAP Paging on pcap: {r_ngap_paging.stderr}"

    # 3. RRC Paging (gNB -> UE over Uu)
    r_rrc_paging = subprocess.run(
        [TSHARK, "-n", "-r", pcapng_path, "-Y", "nr-rrc.paging_element", "-T", "fields", "-e", "frame.number"],
        capture_output=True, text=True,
    )
    frames_rrc_paging = [int(f.strip()) for f in r_rrc_paging.stdout.strip().splitlines() if f.strip()]
    assert len(frames_rrc_paging) >= 1, f"Missing RRC Paging on pcap: {r_rrc_paging.stderr}"

    # 4. InitialUEMessage containing Service Request (UE/gNB -> AMF)
    r_init_ue = subprocess.run(
        [TSHARK, "-n", "-r", pcapng_path, "-Y", "ngap.procedureCode == 15", "-T", "fields", "-e", "frame.number"],
        capture_output=True, text=True,
    )
    frames_init_ue = [int(f.strip()) for f in r_init_ue.stdout.strip().splitlines() if f.strip()]
    frames_init_ue_sr = [f for f in frames_init_ue if f > frames_rrc_paging[0]]
    assert len(frames_init_ue_sr) >= 1, f"Missing NGAP InitialUEMessage for Service Request on pcap: {r_init_ue.stderr}"

    # Strict chronological order check:
    # PFCP Session Report -> NGAP Paging -> RRC Paging -> InitialUEMessage (carrying Service Request)
    assert frames_pfcp_rep[0] < frames_ngap_paging[0] < frames_rrc_paging[0] < frames_init_ue_sr[0], (
        f"Out of order paging sequence: PFCP Report frame {frames_pfcp_rep[0]}, "
        f"NGAP Paging frame {frames_ngap_paging[0]}, RRC Paging frame {frames_rrc_paging[0]}, "
        f"InitialUEMessage (Service Request) frame {frames_init_ue_sr[0]}"
    )
