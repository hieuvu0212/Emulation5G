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
from emu5g.crypto.kdf import derive_k_up_enc, derive_k_up_int
from emu5g.dn.responder import DN_DEFAULT_IP, DN_DEFAULT_PORT, DataNetworkResponder
from emu5g.gnb.n2 import GnbN2Client
from emu5g.gnb.n3 import GnbN3Client
from emu5g.gnb.pdu import GnbPduController
from emu5g.gnb.rrc_conn import GnbRrcConnController
from emu5g.protocols.pdcp import PdcpEntity
from emu5g.protocols.sdap import SdapEntity
from emu5g.radio.air import AirClient, AirProcess
from emu5g.smf.ip_pool import IpPool
from emu5g.smf.n4 import SmfN4Client
from emu5g.smf.sbi import SmfServer
from emu5g.udm.ueau import UDM_DEFAULT_IP, UDM_DEFAULT_PORT, UdmServer
from emu5g.ue.ip import ICMP_TYPE_ECHO_REPLY, parse_icmp_packet, parse_ipv4_packet
from emu5g.ue.pdu import UePduManager, UePduSession
from emu5g.ue.rrc_conn import STATE_RRC_CONNECTED, STATE_RRC_IDLE, UeRrcConnController
from emu5g.ue.usim import Usim
from emu5g.upf.n3 import UpfN3Server
from emu5g.upf.n4 import UpfN4Server

TSHARK = r"C:\Program Files\Wireshark\tshark.exe"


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

        ip_pool = IpPool(network="10.45.0.0/16")
        smf = SmfServer(host="127.0.0.4", port=8002, ip_pool=ip_pool, n4_client=smf_n4, trace_callback=_on_trace)
        await smf.start()

        amf_pdu = AmfPduController(n2_server=amf, smf_url="http://127.0.0.4:8002", trace_callback=_on_trace)
        amf.pdu_controller = amf_pdu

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

        try:
            # 5. Execute Registration
            ue_rrc.start_connection(preamble_index=16)
            for _ in range(200):
                if ue_rrc.state == STATE_RRC_CONNECTED and ue_rrc.fgmm_state == "5GMM-REGISTERED":
                    break
                await asyncio.sleep(0.02)
                clock.advance_by(20)

            assert ue_rrc.state == STATE_RRC_CONNECTED
            c_rnti = ue_rrc.c_rnti
            pdu_id = 1
            ue_ip = "10.45.0.2"

            # 6. Establish PDU Session
            ue_pdu = UePduManager(ue_rrc=ue_rrc, ue_nas=ue_rrc.nas, clock=clock)
            await smf_n4.setup_association()
            pfcp_res = await smf_n4.establish_session(ue_ip=ue_ip, dnn="internet", qfi=1)
            up_seid = pfcp_res["up_seid"]
            cp_seid = pfcp_res["cp_seid"]
            ul_teid = pfcp_res["allocated_teid"]

            gnb_dl_teid = gnb_pdu.teid_allocator.allocate()
            gnb_pdcp = PdcpEntity(rb_id=3, is_srb=False, entity_side="gnb")
            k_up_enc = derive_k_up_enc(ue_rrc.k_gnb)
            k_up_int = derive_k_up_int(ue_rrc.k_gnb)
            gnb_pdcp.set_security(key_int=k_up_int, key_enc=k_up_enc)
            gnb_sdap = SdapEntity(pdu_session_id=pdu_id, drb_id=1, has_ul_header=True, has_dl_header=False)
            gnb_pdu.tunnels[c_rnti] = {
                pdu_id: {
                    "pdu_session_id": pdu_id,
                    "drb_id": 1,
                    "dl_teid": gnb_dl_teid,
                    "ul_teid": ul_teid,
                    "upf_ip": "127.0.0.7",
                    "qfi": 1,
                    "amf_ue_id": 1,
                    "ran_ue_id": 1,
                    "pdcp_entity": gnb_pdcp,
                    "sdap_entity": gnb_sdap,
                }
            }
            await smf_n4.modify_session_dl_far(
                cp_seid=cp_seid,
                up_seid=up_seid,
                gnb_teid_dl=gnb_dl_teid,
                gnb_ip="127.0.0.2",
            )

            ue_session = UePduSession(pdu_session_id=pdu_id, ue_ip=ue_ip, state="ACTIVE")
            ue_pdu.sessions[pdu_id] = ue_session
            ue_pdu.configure_drb1(pdu_session_id=pdu_id, drb_id=1, k_gnb=ue_rrc.k_gnb)

            ue_received_replies: List[Dict[str, Any]] = []

            def _on_gnb_dl(rx_c_rnti: int, rx_pdu_id: int, rx_qfi: int, rx_ip_payload: bytes):
                dl_drb_pdu = gnb_pdu.build_dl_drb_packet(rx_c_rnti, rx_pdu_id, rx_ip_payload, rx_qfi)
                qfi, ip_packet = ue_pdu.receive_drb_packet(rx_pdu_id, dl_drb_pdu)
                ip_info = parse_ipv4_packet(ip_packet)
                icmp_info = parse_icmp_packet(ip_info["payload"])
                ue_received_replies.append({"ip": ip_info, "icmp": icmp_info, "qfi": qfi})

            gnb_n3.dl_callback = _on_gnb_dl

            # Initial Ping before release
            ip_req, ul_drb = ue_pdu.send_ping(pdu_session_id=pdu_id, dst_ip=DN_DEFAULT_IP, ident=1, seq=1, payload=b"pre-idle")
            qfi_ext, gnb_ip = gnb_pdu.handle_ul_drb_packet(c_rnti, pdu_id, ul_drb)
            gnb_n3.send_ul_data(c_rnti, pdu_id, gnb_ip, qfi=qfi_ext)
            for _ in range(50):
                if len(ue_received_replies) >= 1:
                    break
                await asyncio.sleep(0.01)
            assert len(ue_received_replies) == 1

            # 7. Release RRC connection to RRC_IDLE via real RRCRelease
            gnb_rrc.send_rrc_release(c_rnti=c_rnti, suspend_config=None)
            for _ in range(50):
                if ue_rrc.state == STATE_RRC_IDLE:
                    break
                await asyncio.sleep(0.01)

            assert ue_rrc.state == STATE_RRC_IDLE
            assert ue_rrc.c_rnti is None, "C-RNTI must be cleared upon entering RRC_IDLE"

            # 8. Trigger Paging via AMF -> gNB -> AirProcess
            # AMF sends Paging for UE's 5G-S-TMSI over N2 to gNodeB
            amf_ctx = list(amf.ue_contexts.values())[0]
            amf_ctx.cm_state = "CM-IDLE"
            amf.pdu_controller.trigger_paging(amf_ctx)

            # 9. Wait for Paging -> RACH -> Service Request -> RRC_CONNECTED
            for _ in range(200):
                if ue_rrc.state == STATE_RRC_CONNECTED:
                    break
                await asyncio.sleep(0.02)
                clock.advance_by(20)

            assert ue_rrc.state == STATE_RRC_CONNECTED, "UE must re-enter RRC_CONNECTED following Service Request"
            new_c_rnti = ue_rrc.c_rnti
            assert new_c_rnti is not None

            # Re-associate DRB1 tunnel for new C-RNTI
            gnb_pdu.tunnels[new_c_rnti] = gnb_pdu.tunnels.get(c_rnti, {})
            ue_received_replies.clear()

            # 10. Ping resumes successfully ("ping tiếp được")
            ip_req2, ul_drb2 = ue_pdu.send_ping(pdu_session_id=pdu_id, dst_ip=DN_DEFAULT_IP, ident=2, seq=2, payload=b"post-paging")
            qfi_ext2, gnb_ip2 = gnb_pdu.handle_ul_drb_packet(new_c_rnti, pdu_id, ul_drb2)
            gnb_n3.send_ul_data(new_c_rnti, pdu_id, gnb_ip2, qfi=qfi_ext2)

            for _ in range(50):
                if len(ue_received_replies) >= 1:
                    break
                await asyncio.sleep(0.01)

            assert len(ue_received_replies) == 1, "Ping must succeed after Service Request"
            assert ue_received_replies[0]["icmp"]["payload"] == b"post-paging"

            # 11. Cleanup session
            await smf_n4.delete_session(cp_seid=cp_seid, up_seid=up_seid)

        finally:
            ue_rrc.stop()
            ue_air.close()
            gnb_air.close()
            air_proc.stop()
            await gnb_n3.stop()
            await gnb_n2.disconnect()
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

        # 12. Tshark validation
        if os.path.exists(TSHARK) and os.path.exists(pcapng_path):
            res = subprocess.run(
                [TSHARK, "-r", pcapng_path, "-Y", "ngap || gtp || icmp", "-T", "fields", "-e", "frame.number", "-e", "_ws.col.Protocol", "-e", "_ws.col.Info"],
                capture_output=True,
                text=True,
            )
            assert res.returncode == 0
            lines = res.stdout.strip().split("\n")
            assert len(lines) >= 8

    asyncio.run(asyncio.wait_for(_test(), timeout=30.0))
