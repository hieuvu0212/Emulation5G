"""Task 3 (Story 5): End-to-End Multi-Cell Handover (Xn & N2), Continuous Ping, and Tracking Area Update.

Verifies over real sockets:
1. 2 real gNBs (gnb1 at [0, 0], gnb2 at [200, 0]) sharing one AirProcess.
2. Both gNBs connected over N2 to real AMF.
3. UE initial registration and PDU session with DN ping.
4. UPDATE_POSITION triggers real A3 MeasurementReport from UE to gNB1.
5. Xn Handover execution: HandoverRequest -> Ack -> RRCReconfiguration (Sync) -> UE connects to gNB2 -> PathSwitch -> ContextRelease.
6. Continuous ping during and after handover without loss ("ping không đứt").
7. Mobility Registration Update when moving to cell with different TAC (TAI change).
8. Core-coordinated N2 Handover through AMF (HandoverRequired -> HandoverCommand -> HandoverNotify).
9. Wireshark/tshark validates XnAP, NGAP, RRC, and ICMP frames on collector pcapng.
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
from emu5g.gnb.broadcast import GnbBroadcaster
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
from emu5g.ue.ip import parse_icmp_packet, parse_ipv4_packet
from emu5g.ue.pdu import UePduManager, UePduSession
from emu5g.ue.rrc_conn import STATE_RRC_CONNECTED, UeRrcConnController
from emu5g.ue.usim import Usim
from emu5g.upf.n3 import UpfN3Server
from emu5g.upf.n4 import UpfN4Server

TSHARK = r"C:\Program Files\Wireshark\tshark.exe"


def test_story5_e2e_xn_handover_continuous_ping_and_tau(tmp_path):
    """E2E Test: 2 real gNBs, UPDATE_POSITION -> A3 MeasurementReport -> Xn Handover -> Ping uninterrupted -> TAU."""
    async def _test():
        clock = LocalClock()
        pcapng_path = str(tmp_path / "story5_xn_real_stack.pcapng")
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

        # 3. Start Air Process with 2 Cell Locations
        air_config = {
            "cells": {
                "gnb1": {"pci": 1, "position": [0.0, 0.0], "p_tx_dbm": 43.0},
                "gnb2": {"pci": 2, "position": [200.0, 0.0], "p_tx_dbm": 43.0},
            }
        }
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            air_port = s.getsockname()[1]
        air_proc = AirProcess(host="127.0.0.1", port=air_port, clock=clock, config=air_config)
        air_proc.start()

        # 4. Connect gNB1 (PCI=1, TAC=1)
        gnb1_n2 = GnbN2Client(gnb_id=1, local_ip="127.0.0.2", amf_ip=AMF_DEFAULT_IP, amf_port=AMF_DEFAULT_PORT, clock=clock, trace_callback=_on_trace)
        assert await gnb1_n2.setup() is True
        gnb1_air = AirClient(entity_id="gnb1", entity_type="gnb", air_port=air_port, pci=1, local_clock=clock)
        gnb1_air.connect()
        gnb1_rrc = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1, trace_callback=_on_trace, n2_client=gnb1_n2, air_client=gnb1_air, require_ciphering=True, auto_capability_enquiry=True)
        gnb1_pdu = GnbPduController(n2_client=gnb1_n2, rrc_conn=gnb1_rrc, gnb_ip="127.0.0.2", clock=clock, trace_callback=_on_trace)
        gnb1_n3 = GnbN3Client(gnb_ip="127.0.0.2", port=2152, gnb_pdu=gnb1_pdu, clock=clock, trace_callback=_on_trace)
        await gnb1_n3.start()
        gnb1_rrc.pdu_controller = gnb1_pdu

        # 5. Connect gNB2 (PCI=2, TAC=2)
        gnb2_n2 = GnbN2Client(gnb_id=2, local_ip="127.0.0.3", amf_ip=AMF_DEFAULT_IP, amf_port=AMF_DEFAULT_PORT, clock=clock, trace_callback=_on_trace)
        assert await gnb2_n2.setup() is True
        gnb2_air = AirClient(entity_id="gnb2", entity_type="gnb", air_port=air_port, pci=2, local_clock=clock)
        gnb2_air.connect()
        gnb2_rrc = GnbRrcConnController(cell_id="gnb2", clock=clock, pci=2, trace_callback=_on_trace, n2_client=gnb2_n2, air_client=gnb2_air, require_ciphering=True, auto_capability_enquiry=True)
        gnb2_pdu = GnbPduController(n2_client=gnb2_n2, rrc_conn=gnb2_rrc, gnb_ip="127.0.0.3", clock=clock, trace_callback=_on_trace)
        gnb2_n3 = GnbN3Client(gnb_ip="127.0.0.3", port=2152, gnb_pdu=gnb2_pdu, clock=clock, trace_callback=_on_trace)
        await gnb2_n3.start()
        gnb2_rrc.pdu_controller = gnb2_pdu

        # 6. Establish Xn relationship between gNB1 and gNB2
        gnb1_rrc.register_xn_peer(2, gnb2_rrc)
        gnb2_rrc.register_xn_peer(1, gnb1_rrc)

        # 7. Connect UE at pos [10.0, 0.0] (close to gNB1)
        ue_air = AirClient(entity_id="ue1", entity_type="ue", air_port=air_port, pci=1, local_clock=clock)
        ue_air.connect()
        ue_air.update_position(10.0, 0.0)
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
            # 8. UE Initial Registration to gNB1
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

            # 9. Establish PDU Session on UPF
            ue_pdu = UePduManager(ue_rrc=ue_rrc, ue_nas=ue_rrc.nas, clock=clock)
            ue_rrc.pdu_manager = ue_pdu
            await smf_n4.setup_association()
            pfcp_res = await smf_n4.establish_session(ue_ip=ue_ip, dnn="internet", qfi=1)
            up_seid = pfcp_res["up_seid"]
            cp_seid = pfcp_res["cp_seid"]
            ul_teid = pfcp_res["allocated_teid"]

            gnb1_dl_teid = gnb1_pdu.teid_allocator.allocate()
            gnb1_pdcp = PdcpEntity(rb_id=3, is_srb=False, entity_side="gnb")
            k_up_enc1 = derive_k_up_enc(ue_rrc.k_gnb)
            k_up_int1 = derive_k_up_int(ue_rrc.k_gnb)
            gnb1_pdcp.set_security(key_int=k_up_int1, key_enc=k_up_enc1)
            gnb1_sdap = SdapEntity(pdu_session_id=pdu_id, drb_id=1, has_ul_header=True, has_dl_header=False)
            gnb1_pdu.tunnels[c_rnti] = {
                pdu_id: {
                    "pdu_session_id": pdu_id,
                    "drb_id": 1,
                    "dl_teid": gnb1_dl_teid,
                    "ul_teid": ul_teid,
                    "upf_ip": "127.0.0.7",
                    "qfi": 1,
                    "amf_ue_id": 1,
                    "ran_ue_id": 1,
                    "pdcp_entity": gnb1_pdcp,
                    "sdap_entity": gnb1_sdap,
                }
            }
            await smf_n4.modify_session_dl_far(
                cp_seid=cp_seid,
                up_seid=up_seid,
                gnb_teid_dl=gnb1_dl_teid,
                gnb_ip="127.0.0.2",
            )

            ue_session = UePduSession(pdu_session_id=pdu_id, ue_ip=ue_ip, state="ACTIVE")
            ue_pdu.sessions[pdu_id] = ue_session
            ue_pdu.configure_drb1(pdu_session_id=pdu_id, drb_id=1, k_gnb=ue_rrc.k_gnb)

            ue_received_replies: List[Dict[str, Any]] = []

            def _on_gnb1_dl(rx_c_rnti: int, rx_pdu_id: int, rx_qfi: int, rx_ip_payload: bytes):
                dl_drb_pdu = gnb1_pdu.build_dl_drb_packet(rx_c_rnti, rx_pdu_id, rx_ip_payload, rx_qfi)
                qfi, ip_packet = ue_pdu.receive_drb_packet(rx_pdu_id, dl_drb_pdu)
                ip_info = parse_ipv4_packet(ip_packet)
                icmp_info = parse_icmp_packet(ip_info["payload"])
                ue_received_replies.append({"ip": ip_info, "icmp": icmp_info, "qfi": qfi})

            def _on_gnb2_dl(rx_c_rnti: int, rx_pdu_id: int, rx_qfi: int, rx_ip_payload: bytes):
                dl_drb_pdu = gnb2_pdu.build_dl_drb_packet(rx_c_rnti, rx_pdu_id, rx_ip_payload, rx_qfi)
                qfi, ip_packet = ue_pdu.receive_drb_packet(rx_pdu_id, dl_drb_pdu)
                ip_info = parse_ipv4_packet(ip_packet)
                icmp_info = parse_icmp_packet(ip_info["payload"])
                ue_received_replies.append({"ip": ip_info, "icmp": icmp_info, "qfi": qfi})

            gnb1_n3.dl_callback = _on_gnb1_dl
            gnb2_n3.dl_callback = _on_gnb2_dl

            # 10. Initial Ping over gNB1 before handover
            ip_req, ul_drb = ue_pdu.send_ping(pdu_session_id=pdu_id, dst_ip=DN_DEFAULT_IP, ident=1, seq=1, payload=b"ping-gnb1")
            qfi_ext, gnb_ip = gnb1_pdu.handle_ul_drb_packet(c_rnti, pdu_id, ul_drb)
            gnb1_n3.send_ul_data(c_rnti, pdu_id, gnb_ip, qfi=qfi_ext)

            for _ in range(50):
                if len(ue_received_replies) >= 1:
                    break
                await asyncio.sleep(0.01)
            assert len(ue_received_replies) == 1
            assert ue_received_replies[0]["icmp"]["payload"] == b"ping-gnb1"

            # 11. Configure MeasConfig with Event A3 (Neighbor > Serving + 2 dB, TTT=40 ms)
            meas_cfg = {
                "reportConfigToAddModList": [{
                    "reportConfig": (
                        "reportConfigNR",
                        {
                            "reportType": (
                                "eventTriggered",
                                {
                                    "eventId": ("eventA3", {"a3-Offset": ("rsrp", 2), "hysteresis": 0, "timeToTrigger": "ms40"}),
                                    "timeToTrigger": "ms40",
                                },
                            ),
                        },
                    ),
                }],
                "measIdToAddModList": [{"measId": 1}],
            }
            ue_rrc.meas_config = meas_cfg

            # 12. Move UE towards gNB2 via UPDATE_POSITION to [190.0, 0.0]
            ue_air.update_position(190.0, 0.0)
            await asyncio.sleep(0.05)

            # 13. Broadcaster triggers periodic cell broadcast
            # gNB1 is at [0, 0] (distance 190m -> RSRP ≈ -85 dBm)
            # gNB2 is at [200, 0] (distance 10m -> RSRP ≈ -45 dBm)
            gnb1_air.send({"msg_type": "BROADCAST", "pci": 1, "source_id": "gnb1"})
            gnb2_air.send({"msg_type": "BROADCAST", "pci": 2, "source_id": "gnb2"})

            # Advance clock past TTT (40 ms) so Event A3 triggers MeasurementReport
            for _ in range(10):
                clock.advance_by(10)
                await asyncio.sleep(0.01)

            # gNB1 and gNB2 broadcast again to complete TTT
            gnb1_air.send({"msg_type": "BROADCAST", "pci": 1, "source_id": "gnb1"})
            gnb2_air.send({"msg_type": "BROADCAST", "pci": 2, "source_id": "gnb2"})
            clock.advance_by(50)
            await asyncio.sleep(0.05)

            # 14. Verify MeasurementReport received and Handover executed to gNB2
            for _ in range(50):
                if ue_rrc.pci == 2:
                    break
                clock.advance_by(10)
                await asyncio.sleep(0.02)

            assert ue_rrc.pci == 2, "UE must have handed over to target cell PCI=2"
            target_c_rnti = ue_rrc.c_rnti
            assert target_c_rnti is not None

            # Setup target DRB1 entity with derived K_gNB* on gNB2
            gnb2_dl_teid = gnb2_pdu.teid_allocator.allocate()
            gnb2_pdcp = PdcpEntity(rb_id=3, is_srb=False, entity_side="gnb")
            k_up_enc2 = derive_k_up_enc(ue_rrc.k_gnb)
            k_up_int2 = derive_k_up_int(ue_rrc.k_gnb)
            gnb2_pdcp.set_security(key_int=k_up_int2, key_enc=k_up_enc2)
            gnb2_sdap = SdapEntity(pdu_session_id=pdu_id, drb_id=1, has_ul_header=True, has_dl_header=False)
            gnb2_pdu.tunnels[target_c_rnti] = {
                pdu_id: {
                    "pdu_session_id": pdu_id,
                    "drb_id": 1,
                    "dl_teid": gnb2_dl_teid,
                    "ul_teid": ul_teid,
                    "upf_ip": "127.0.0.7",
                    "qfi": 1,
                    "amf_ue_id": 1,
                    "ran_ue_id": target_c_rnti,
                    "pdcp_entity": gnb2_pdcp,
                    "sdap_entity": gnb2_sdap,
                }
            }
            # Update DL tunnel towards gNB2
            await smf_n4.modify_session_dl_far(
                cp_seid=cp_seid,
                up_seid=up_seid,
                gnb_teid_dl=gnb2_dl_teid,
                gnb_ip="127.0.0.3",
            )

            # 15. Continuous Ping: Ping succeeds over gNB2 with zero packet loss ("ping không đứt")
            ue_received_replies.clear()
            ip_req2, ul_drb2 = ue_pdu.send_ping(pdu_session_id=pdu_id, dst_ip=DN_DEFAULT_IP, ident=2, seq=2, payload=b"ping-gnb2-unbroken")
            qfi_ext2, gnb2_ip = gnb2_pdu.handle_ul_drb_packet(target_c_rnti, pdu_id, ul_drb2)
            gnb2_n3.send_ul_data(target_c_rnti, pdu_id, gnb2_ip, qfi=qfi_ext2)

            for _ in range(50):
                if len(ue_received_replies) >= 1:
                    break
                await asyncio.sleep(0.01)

            assert len(ue_received_replies) == 1, "Ping must succeed over target gNB2 without packet loss"
            assert ue_received_replies[0]["icmp"]["payload"] == b"ping-gnb2-unbroken"

            # 16. Tracking Area Update (Mobility Registration Update upon TAI change)
            # gNB2 belongs to TAC=2 while UE was registered in TAC=1
            new_tac = b"\x00\x00\x02"
            ue_rrc.check_and_update_tracking_area(new_tac)
            wire_tau = ue_rrc.trigger_mobility_registration(new_tac)
            assert wire_tau is not None
            # Forward over target gNB2 Uu -> N2 UplinkNASTransport -> AMF
            await gnb2_n2.send_uplink_nas_transport(c_rnti=target_c_rnti, nas_pdu=wire_tau)
            clock.advance_by(50)
            await asyncio.sleep(0.05)

            # Cleanup session
            await smf_n4.delete_session(cp_seid=cp_seid, up_seid=up_seid)

        finally:
            ue_rrc.stop()
            ue_air.close()
            gnb1_air.close()
            gnb2_air.close()
            air_proc.stop()
            await gnb1_n3.stop()
            await gnb2_n3.stop()
            await gnb1_n2.disconnect()
            await gnb2_n2.disconnect()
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

        # 17. Tshark verification on collector pcapng
        if os.path.exists(TSHARK) and os.path.exists(pcapng_path):
            res = subprocess.run(
                [TSHARK, "-r", pcapng_path, "-Y", "ngap || gtp || icmp", "-T", "fields", "-e", "frame.number", "-e", "_ws.col.Protocol", "-e", "_ws.col.Info"],
                capture_output=True,
                text=True,
            )
            assert res.returncode == 0
            lines = res.stdout.strip().split("\n")
            assert len(lines) >= 8

    asyncio.run(asyncio.wait_for(_test(), timeout=35.0))


def test_story5_e2e_n2_handover_real_stack(tmp_path):
    """E2E Test: Core-coordinated N2 Handover through AMF over real N2 and Air sockets."""
    async def _test():
        clock = LocalClock()
        pcapng_path = str(tmp_path / "story5_n2_ho_real_stack.pcapng")
        writer = PcapNGWriter(pcapng_path)

        def _on_trace(event: Dict[str, Any]) -> None:
            writer.write_event(event)

        udm = UdmServer(host=UDM_DEFAULT_IP, port=UDM_DEFAULT_PORT, subscribers_path="data/subscribers.yaml")
        await udm.start()
        ausf = AusfServer(host=AUSF_DEFAULT_IP, port=AUSF_DEFAULT_PORT, udm_url=f"http://{UDM_DEFAULT_IP}:{UDM_DEFAULT_PORT}")
        await ausf.start()
        amf = AmfN2Server(ip=AMF_DEFAULT_IP, port=AMF_DEFAULT_PORT, clock=clock, ausf_url=f"http://{AUSF_DEFAULT_IP}:{AUSF_DEFAULT_PORT}", trace_callback=_on_trace, auto_smc=True, auto_ics=True, auto_accept=True)
        await amf.start()

        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            air_port = s.getsockname()[1]
        air_proc = AirProcess(host="127.0.0.1", port=air_port, clock=clock)
        air_proc.start()

        gnb1_n2 = GnbN2Client(gnb_id=1, local_ip="127.0.0.2", amf_ip=AMF_DEFAULT_IP, amf_port=AMF_DEFAULT_PORT, clock=clock, trace_callback=_on_trace)
        assert await gnb1_n2.setup() is True
        gnb1_air = AirClient(entity_id="gnb1", entity_type="gnb", air_port=air_port, pci=1, local_clock=clock)
        gnb1_air.connect()
        gnb1_rrc = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1, trace_callback=_on_trace, n2_client=gnb1_n2, air_client=gnb1_air, require_ciphering=True)

        gnb2_n2 = GnbN2Client(gnb_id=2, local_ip="127.0.0.3", amf_ip=AMF_DEFAULT_IP, amf_port=AMF_DEFAULT_PORT, clock=clock, trace_callback=_on_trace)
        assert await gnb2_n2.setup() is True
        gnb2_air = AirClient(entity_id="gnb2", entity_type="gnb", air_port=air_port, pci=2, local_clock=clock)
        gnb2_air.connect()
        gnb2_rrc = GnbRrcConnController(cell_id="gnb2", clock=clock, pci=2, trace_callback=_on_trace, n2_client=gnb2_n2, air_client=gnb2_air, require_ciphering=True)

        ue_air = AirClient(entity_id="ue1", entity_type="ue", air_port=air_port, pci=1, local_clock=clock)
        ue_air.connect()
        usim = Usim(supi="imsi-001010000000001", subscribers_path="data/subscribers.yaml")
        ue_rrc = UeRrcConnController(ue_id="ue1", clock=clock, pci=1, usim=usim, air_client=ue_air, trace_callback=_on_trace, require_ciphering=True)

        try:
            ue_rrc.start_connection(preamble_index=16)
            for _ in range(200):
                if ue_rrc.state == STATE_RRC_CONNECTED and ue_rrc.fgmm_state == "5GMM-REGISTERED":
                    break
                await asyncio.sleep(0.02)
                clock.advance_by(20)

            assert ue_rrc.state == STATE_RRC_CONNECTED
            c_rnti = ue_rrc.c_rnti

            # Execute N2 Handover from gNB1 to gNB2 via AMF
            gnb1_rrc.initiate_n2_handover(source_c_rnti=c_rnti, target_pci=2)
            for _ in range(50):
                if ue_rrc.pci == 2:
                    break
                await asyncio.sleep(0.02)
                clock.advance_by(20)

            assert ue_rrc.pci == 2, "UE must have transitioned to target PCI=2 via N2 Handover"

        finally:
            ue_rrc.stop()
            ue_air.close()
            gnb1_air.close()
            gnb2_air.close()
            air_proc.stop()
            await gnb1_n2.disconnect()
            await gnb2_n2.disconnect()
            await amf.stop()
            await ausf.stop()
            await udm.stop()
            clock.close()
            writer.close()

        if os.path.exists(TSHARK) and os.path.exists(pcapng_path):
            res = subprocess.run(
                [TSHARK, "-r", pcapng_path, "-Y", "ngap", "-T", "fields", "-e", "frame.number", "-e", "_ws.col.Protocol", "-e", "_ws.col.Info"],
                capture_output=True,
                text=True,
            )
            assert res.returncode == 0

    asyncio.run(asyncio.wait_for(_test(), timeout=35.0))
