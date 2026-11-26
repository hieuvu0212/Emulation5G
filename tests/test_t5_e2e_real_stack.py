"""Task 3 (Story 5): End-to-End Multi-Cell Handover (Xn & N2), Continuous Ping, and Tracking Area Update.

Verifies over real sockets:
1. 2 real gNBs (gnb1 at [0, 0], gnb2 at [200, 0]) sharing one AirProcess.
2. Both gNBs connected over N2 (NGAP TCP) to real AMF.
3. UE initial registration and PDU session with real DN ping over AirProcess user plane.
4. GnbBroadcaster periodic broadcast in virtual time (gNB1 TAC=1, gNB2 TAC=2).
5. UPDATE_POSITION triggers real A3 MeasurementReport from UE to gNB1.
6. Real Xn TCP socket between gNBs: HandoverRequest -> HandoverRequestAcknowledge.
7. RRCReconfiguration (reconfigurationWithSync) over Air -> UE switches to gNB2 -> RRCReconfigurationComplete.
8. Real Path Switch over N2 -> AMF -> SMF -> UPF DL FAR update -> PathSwitchRequestAcknowledge -> Xn UEContextRelease.
9. Continuous ping 1 packet / 20 ms virtual time during and after handover with packet loss counted and recorded.
10. Autonomous Mobility Registration Update (TAU) triggered when UE reads TAC=2 from SIB1 broadcast of gNB2.
11. Core-coordinated N2 Handover triggered by MeasurementReport when gNB has no Xn peer to target cell, with PDU session and ping.
12. Wireshark/tshark validates XnAP HandoverRequest/Ack, NGAP PathSwitchRequest/Ack, and new Registration Accept.
"""

import asyncio
import logging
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
from emu5g.crypto.kdf import derive_k_up_enc, derive_k_up_int
from emu5g.dn.responder import DN_DEFAULT_IP, DN_DEFAULT_PORT, DataNetworkResponder
from emu5g.gnb.broadcast import GnbBroadcaster
from emu5g.gnb.n2 import GnbN2Client
from emu5g.gnb.n3 import GnbN3Client
from emu5g.gnb.pdu import GnbPduController
from emu5g.gnb.rrc_conn import GnbRrcConnController
from emu5g.gnb.xn import GnbXnServer
from emu5g.protocols.pdcp import PdcpEntity
from emu5g.protocols.sdap import SdapEntity
from emu5g.radio.air import AirClient, AirProcess
from emu5g.smf.ip_pool import IpPool
from emu5g.smf.n4 import SmfN4Client
from emu5g.smf.sbi import SmfServer
from emu5g.udm.ueau import UDM_DEFAULT_IP, UDM_DEFAULT_PORT, UdmServer
from emu5g.ue.pdu import UePduManager
from emu5g.ue.rrc_conn import STATE_RRC_CONNECTED, UeRrcConnController
from emu5g.ue.usim import Usim
from emu5g.upf.n3 import UpfN3Server
from emu5g.upf.n4 import UpfN4Server

logger = logging.getLogger(__name__)
TSHARK = os.environ.get("TSHARK") or shutil.which("tshark") or r"D:\Tools\Wireshark\tshark.exe"


def test_story5_e2e_xn_handover_continuous_ping_and_tau(tmp_path):
    """E2E Test: 2 real gNBs with real Xn TCP socket, UPDATE_POSITION -> A3 MeasurementReport -> Xn Handover -> Path Switch -> Ping uninterrupted -> TAU."""
    async def _test():
        clock = LocalClock()
        pcapng_path = str(tmp_path / "story5_xn_real_stack.pcapng")
        writer = PcapNGWriter(pcapng_path)

        def _on_trace(event: Dict[str, Any]) -> None:
            writer.write_event(event)

        # 1. Start Core NFs (AMF configured with supported_tac=[TAC1, TAC2])
        udm = UdmServer(host=UDM_DEFAULT_IP, port=UDM_DEFAULT_PORT, subscribers_path="data/subscribers.yaml")
        await udm.start()

        ausf = AusfServer(host=AUSF_DEFAULT_IP, port=AUSF_DEFAULT_PORT, udm_url=f"http://{UDM_DEFAULT_IP}:{UDM_DEFAULT_PORT}")
        await ausf.start()

        amf = AmfN2Server(
            ip=AMF_DEFAULT_IP,
            port=AMF_DEFAULT_PORT,
            clock=clock,
            ausf_url=f"http://{AUSF_DEFAULT_IP}:{AUSF_DEFAULT_PORT}",
            supported_tac=[b"\x00\x00\x01", b"\x00\x00\x02"],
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

        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.4", 0))
            smf_port = s.getsockname()[1]
        ip_pool = IpPool(network="10.45.0.0/16")
        amf_pdu = AmfPduController(n2_server=amf, smf_url=f"http://127.0.0.4:{smf_port}", trace_callback=_on_trace, host="127.0.0.5", port=0)
        await amf_pdu.start()
        amf.pdu_controller = amf_pdu

        smf = SmfServer(host="127.0.0.4", port=smf_port, ip_pool=ip_pool, n4_client=smf_n4, amf_url=amf_pdu.url, trace_callback=_on_trace)
        await smf.start()

        # 3. Start Air Process with 2 Cell Locations
        air_config = {
            "cells": {
                "gnb1": {"pci": 1, "position": [0.0, 0.0], "p_tx_dbm": 43.0},
                "gnb2": {"pci": 2, "position": [200.0, 0.0], "p_tx_dbm": 43.0},
            },
            "rach": {"ra_response_window_ms": 100},
        }
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            air_port = s.getsockname()[1]
        air_proc = AirProcess(host="127.0.0.1", port=air_port, clock=clock, config=air_config)
        air_proc.start()

        # 4. Connect gNB1 (PCI=1, TAC=1, auto_meas_config=True)
        gnb1_n2 = GnbN2Client(gnb_id=1, local_ip="127.0.0.2", amf_ip=AMF_DEFAULT_IP, amf_port=AMF_DEFAULT_PORT, tac=b"\x00\x00\x01", clock=clock, trace_callback=_on_trace)
        assert await gnb1_n2.setup() is True
        gnb1_air = AirClient(entity_id="gnb1", entity_type="gnb", air_port=air_port, pci=1, local_clock=clock)
        gnb1_air.connect()
        gnb1_rrc = GnbRrcConnController(
            cell_id="gnb1", clock=clock, pci=1, trace_callback=_on_trace,
            n2_client=gnb1_n2, air_client=gnb1_air, require_ciphering=True,
            auto_capability_enquiry=True, auto_meas_config=True,
        )
        gnb1_pdu = GnbPduController(n2_client=gnb1_n2, rrc_conn=gnb1_rrc, gnb_ip="127.0.0.2", clock=clock, trace_callback=_on_trace)
        gnb1_n3 = GnbN3Client(gnb_ip="127.0.0.2", port=2152, gnb_pdu=gnb1_pdu, clock=clock, trace_callback=_on_trace)
        await gnb1_n3.start()
        gnb1_pdu.n3_client = gnb1_n3
        gnb1_rrc.pdu_controller = gnb1_pdu

        # 5. Connect gNB2 (PCI=2, TAC=2, auto_meas_config=True)
        gnb2_n2 = GnbN2Client(gnb_id=2, local_ip="127.0.0.3", amf_ip=AMF_DEFAULT_IP, amf_port=AMF_DEFAULT_PORT, tac=b"\x00\x00\x02", clock=clock, trace_callback=_on_trace)
        assert await gnb2_n2.setup() is True
        gnb2_air = AirClient(entity_id="gnb2", entity_type="gnb", air_port=air_port, pci=2, local_clock=clock)
        gnb2_air.connect()
        gnb2_rrc = GnbRrcConnController(
            cell_id="gnb2", clock=clock, pci=2, ip="127.0.0.3", trace_callback=_on_trace,
            n2_client=gnb2_n2, air_client=gnb2_air, require_ciphering=True,
            auto_capability_enquiry=True, auto_meas_config=True,
        )
        gnb2_pdu = GnbPduController(n2_client=gnb2_n2, rrc_conn=gnb2_rrc, gnb_ip="127.0.0.3", clock=clock, trace_callback=_on_trace)
        gnb2_n3 = GnbN3Client(gnb_ip="127.0.0.3", port=2152, gnb_pdu=gnb2_pdu, clock=clock, trace_callback=_on_trace)
        await gnb2_n3.start()
        gnb2_pdu.n3_client = gnb2_n3
        gnb2_rrc.pdu_controller = gnb2_pdu

        # 6. Real Xn TCP Servers for gNB1 and gNB2
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s1:
            s1.bind(("127.0.0.2", 0))
            xn1_port = s1.getsockname()[1]
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s2:
            s2.bind(("127.0.0.3", 0))
            xn2_port = s2.getsockname()[1]

        gnb1_xn = GnbXnServer(gnb_pci=1, host="127.0.0.2", port=xn1_port, rrc_conn=gnb1_rrc, clock=clock, trace_callback=_on_trace)
        await gnb1_xn.start()
        gnb2_xn = GnbXnServer(gnb_pci=2, host="127.0.0.3", port=xn2_port, rrc_conn=gnb2_rrc, clock=clock, trace_callback=_on_trace)
        await gnb2_xn.start()

        gnb1_xn.register_peer(peer_pci=2, host="127.0.0.3", port=xn2_port)
        gnb2_xn.register_peer(peer_pci=1, host="127.0.0.2", port=xn1_port)
        gnb1_rrc.xn_server = gnb1_xn
        gnb2_rrc.xn_server = gnb2_xn

        # 7. Start periodic broadcasters for gNB1 (TAC=1) and gNB2 (TAC=2)
        bc1 = GnbBroadcaster(cell_id="gnb1", clock=clock, pci=1, tac=1, broadcast_callback=lambda ev: gnb1_air.send(ev), trace_callback=_on_trace)
        bc2 = GnbBroadcaster(cell_id="gnb2", clock=clock, pci=2, tac=2, broadcast_callback=lambda ev: gnb2_air.send(ev), trace_callback=_on_trace)
        bc1.start()
        bc2.start()

        # 8. Connect UE at pos [10.0, 0.0] (close to gNB1)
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
        ue_pdu = UePduManager(ue_rrc=ue_rrc, ue_nas=ue_rrc.nas, clock=clock)

        try:
            # 9. UE Initial Registration to gNB1
            ue_rrc.start_connection(preamble_index=16)
            for _ in range(200):
                if ue_rrc.state == STATE_RRC_CONNECTED and ue_rrc.fgmm_state == "5GMM-REGISTERED":
                    break
                await asyncio.sleep(0.01)
                clock.advance_by(20)

            assert ue_rrc.state == STATE_RRC_CONNECTED
            c_rnti = ue_rrc.c_rnti
            pdu_id = 1

            # 10. Establish PDU Session via Real NAS over AirProcess
            ue_pdu.initiate_establishment(pdu_session_id=pdu_id, dnn="internet")
            for _ in range(200):
                if pdu_id in ue_pdu.sessions and ue_pdu.sessions[pdu_id].state == "ACTIVE":
                    break
                await asyncio.sleep(0.01)
                clock.advance_by(20)

            assert pdu_id in ue_pdu.sessions
            assert ue_pdu.sessions[pdu_id].state == "ACTIVE"

            # 11. Initial Ping over gNB1 before handover
            for _ in range(50):
                smf_sess = list(smf.sessions.values())[0] if smf.sessions else None
                if smf_sess and (getattr(smf_sess, "gnb_teid_dl", None) or 0) > 0:
                    break
                await asyncio.sleep(0.01)
                clock.advance_by(20)

            ue_pdu.send_ping(pdu_session_id=pdu_id, dst_ip=DN_DEFAULT_IP, ident=1, seq=1, payload=b"ping-pre-ho")
            for _ in range(50):
                if any(p["icmp"]["payload"] == b"ping-pre-ho" for p in ue_pdu.received_pings):
                    break
                await asyncio.sleep(0.01)
                clock.advance_by(20)

            pre_replies = [p for p in ue_pdu.received_pings if p["icmp"]["payload"] == b"ping-pre-ho"]
            assert len(pre_replies) == 1, "Initial ping over gNB1 must succeed"

            # 12. Verify UE automatically received meas_config via auto_meas_config
            for _ in range(50):
                if ue_rrc.meas_config is not None:
                    break
                await asyncio.sleep(0.01)
                clock.advance_by(20)
            assert ue_rrc.meas_config is not None, "UE must receive meas_config via auto_meas_config"

            # 13. Move UE towards gNB2 via UPDATE_POSITION to [190.0, 0.0]
            ue_air.update_position(190.0, 0.0)

            # Continuous ping 1 packet / 20 ms virtual time throughout handover
            total_sent = 0
            for step in range(1, 101):
                total_sent += 1
                ue_pdu.send_ping(pdu_session_id=pdu_id, dst_ip=DN_DEFAULT_IP, ident=100, seq=step, payload=f"ping-{step}".encode())
                clock.advance_by(20)
                await asyncio.sleep(0.01)
                if ue_rrc.pci == 2:
                    break

            assert ue_rrc.pci == 2, "UE must have handed over to target cell PCI=2 over real Xn socket"
            target_c_rnti = ue_rrc.c_rnti
            assert target_c_rnti is not None

            # 14. Wait for Path Switch Request over N2 and UPF DL FAR update with assertion
            smf_sess = None
            for _ in range(50):
                smf_sess = list(smf.sessions.values())[0] if smf.sessions else None
                if smf_sess and smf_sess.gnb_ip == "127.0.0.3":
                    break
                clock.advance_by(20)
                await asyncio.sleep(0.01)

            assert smf_sess and smf_sess.gnb_ip == "127.0.0.3", "Path switch must update SMF session gNB IP to gNB2 (127.0.0.3)"

            # Continue pinging post-handover
            for step in range(total_sent + 1, total_sent + 21):
                total_sent += 1
                ue_pdu.send_ping(pdu_session_id=pdu_id, dst_ip=DN_DEFAULT_IP, ident=100, seq=step, payload=f"ping-{step}".encode())
                clock.advance_by(20)
                await asyncio.sleep(0.01)

            # Assert and record packet loss
            received_pings_100 = [p for p in ue_pdu.received_pings if p.get("icmp", {}).get("ident") == 100]
            lost_packets = total_sent - len(received_pings_100)
            logger.info("Handover continuous ping: sent=%d, received=%d, lost=%d (%.1f%%)",
                        total_sent, len(received_pings_100), lost_packets, (lost_packets / total_sent) * 100)
            print(f"Handover continuous ping: sent={total_sent}, received={len(received_pings_100)}, lost={lost_packets}")
            assert lost_packets <= 10, f"Packet loss too high during handover: lost {lost_packets} of {total_sent}"

            # 15. Autonomous Tracking Area Update (TAU)
            # UE reads SIB1 broadcast from gNB2 (TAC=2) and autonomously initiates Mobility Registration Update
            for _ in range(100):
                if ue_rrc.fgmm_state == "5GMM-REGISTERED" and getattr(ue_rrc, "current_tac", None) == b"\x00\x00\x02":
                    break
                clock.advance_by(20)
                await asyncio.sleep(0.01)

            assert ue_rrc.fgmm_state == "5GMM-REGISTERED"
            assert getattr(ue_rrc, "current_tac", None) == b"\x00\x00\x02", "UE must autonomously update TAC to TAC=2 upon reading SIB1"

            # Cleanup session via NAS
            ue_pdu.initiate_release(pdu_session_id=pdu_id)
            for _ in range(50):
                if ue_pdu.sessions[pdu_id].state == "RELEASED":
                    break
                clock.advance_by(20)
                await asyncio.sleep(0.01)

        finally:
            bc1.stop()
            bc2.stop()
            gnb1_rrc.stop()
            gnb2_rrc.stop()
            ue_rrc.stop()
            ue_air.close()
            gnb1_air.close()
            gnb2_air.close()
            air_proc.stop()
            await gnb1_xn.stop()
            await gnb2_xn.stop()
            await gnb1_n3.stop()
            await gnb2_n3.stop()
            await gnb1_n2.disconnect()
            await gnb2_n2.disconnect()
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
            await asyncio.sleep(0.05)


        return pcapng_path

    pcapng_path = asyncio.run(asyncio.wait_for(_test(), timeout=75.0))

    # 16. Tshark validation on collector pcapng
    assert os.path.exists(TSHARK), f"tshark not found at {TSHARK}"
    assert os.path.exists(pcapng_path), f"PCAPNG not found at {pcapng_path}"

    r_mal = subprocess.run([TSHARK, "-n", "-r", pcapng_path, "-Y", "_ws.malformed"], capture_output=True, text=True)
    assert not r_mal.stdout.strip(), f"Found malformed packets in tshark: {r_mal.stdout}"

    # Verify XnAP HandoverRequest and HandoverRequestAcknowledge on pcap (exact elements, no "||")
    r_xn_req = subprocess.run(
        [TSHARK, "-n", "-r", pcapng_path, "-Y", "xnap.HandoverRequest_element", "-T", "fields", "-e", "frame.number"],
        capture_output=True, text=True,
    )
    frames_xn_req = [int(f.strip()) for f in r_xn_req.stdout.strip().splitlines() if f.strip()]
    assert len(frames_xn_req) >= 1, f"Missing XnAP HandoverRequest on pcap: {r_xn_req.stderr}"

    r_xn_ack = subprocess.run(
        [TSHARK, "-n", "-r", pcapng_path, "-Y", "xnap.HandoverRequestAcknowledge_element", "-T", "fields", "-e", "frame.number"],
        capture_output=True, text=True,
    )
    frames_xn_ack = [int(f.strip()) for f in r_xn_ack.stdout.strip().splitlines() if f.strip()]
    assert len(frames_xn_ack) >= 1, f"Missing XnAP HandoverRequestAcknowledge on pcap: {r_xn_ack.stderr}"

    # Verify NGAP PathSwitchRequest and PathSwitchRequestAcknowledge on pcap (exact elements, no "||")
    r_ps_req = subprocess.run(
        [TSHARK, "-n", "-r", pcapng_path, "-Y", "ngap.PathSwitchRequest_element", "-T", "fields", "-e", "frame.number"],
        capture_output=True, text=True,
    )
    frames_ps_req = [int(f.strip()) for f in r_ps_req.stdout.strip().splitlines() if f.strip()]
    assert len(frames_ps_req) >= 1, f"Missing NGAP PathSwitchRequest on pcap: {r_ps_req.stderr}"

    r_ps_ack = subprocess.run(
        [TSHARK, "-n", "-r", pcapng_path, "-Y", "ngap.PathSwitchRequestAcknowledge_element", "-T", "fields", "-e", "frame.number"],
        capture_output=True, text=True,
    )
    frames_ps_ack = [int(f.strip()) for f in r_ps_ack.stdout.strip().splitlines() if f.strip()]
    assert len(frames_ps_ack) >= 1, f"Missing NGAP PathSwitchRequestAcknowledge on pcap: {r_ps_ack.stderr}"

    # Verify new Registration Accept from autonomous TAU after handover on pcap (exact filter, no "||")
    r_tau_acc = subprocess.run(
        [TSHARK, "-n", "-r", pcapng_path, "-Y", f"nas_5gs.mm.message_type == 0x42 && frame.number > {frames_ps_req[0]}", "-T", "fields", "-e", "frame.number"],
        capture_output=True, text=True,
    )
    frames_tau_acc = [int(f.strip()) for f in r_tau_acc.stdout.strip().splitlines() if f.strip()]
    assert len(frames_tau_acc) >= 1, f"Missing autonomous Registration Accept after handover on pcap: {r_tau_acc.stderr}"

    assert frames_xn_req[0] < frames_xn_ack[0] < frames_ps_req[0] < frames_ps_ack[0] < frames_tau_acc[0], (
        f"Out of order Xn handover & TAU signaling: XnReq={frames_xn_req[0]}, XnAck={frames_xn_ack[0]}, "
        f"PSReq={frames_ps_req[0]}, PSAck={frames_ps_ack[0]}, TAUAcc={frames_tau_acc[0]}"
    )


def test_story5_e2e_n2_handover_real_stack(tmp_path):
    """E2E Test: Core-coordinated N2 Handover triggered by MeasurementReport when gNB has no Xn peer to target, with PDU session and ping."""
    async def _test():
        clock = LocalClock()
        pcapng_path = str(tmp_path / "story5_n2_ho_real_stack.pcapng")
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
            supported_tac=[b"\x00\x00\x01", b"\x00\x00\x02"],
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

        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.4", 0))
            smf_port = s.getsockname()[1]
        ip_pool = IpPool(network="10.45.0.0/16")
        amf_pdu = AmfPduController(n2_server=amf, smf_url=f"http://127.0.0.4:{smf_port}", trace_callback=_on_trace, host="127.0.0.5", port=0)
        await amf_pdu.start()
        amf.pdu_controller = amf_pdu

        smf = SmfServer(host="127.0.0.4", port=smf_port, ip_pool=ip_pool, n4_client=smf_n4, amf_url=amf_pdu.url, trace_callback=_on_trace)
        await smf.start()

        # 3. Start Air Process with 2 Cell Locations
        air_config = {
            "cells": {
                "gnb1": {"pci": 1, "position": [0.0, 0.0], "p_tx_dbm": 43.0},
                "gnb2": {"pci": 2, "position": [200.0, 0.0], "p_tx_dbm": 43.0},
            },
            "rach": {"ra_response_window_ms": 100},
        }
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            air_port = s.getsockname()[1]
        air_proc = AirProcess(host="127.0.0.1", port=air_port, clock=clock, config=air_config)
        air_proc.start()

        # 4. Connect gNB1 (PCI=1, auto_meas_config=True, NO Xn peer to gNB2)
        gnb1_n2 = GnbN2Client(gnb_id=1, local_ip="127.0.0.2", amf_ip=AMF_DEFAULT_IP, amf_port=AMF_DEFAULT_PORT, clock=clock, trace_callback=_on_trace)
        assert await gnb1_n2.setup() is True
        gnb1_air = AirClient(entity_id="gnb1", entity_type="gnb", air_port=air_port, pci=1, local_clock=clock)
        gnb1_air.connect()
        gnb1_rrc = GnbRrcConnController(
            cell_id="gnb1", clock=clock, pci=1, trace_callback=_on_trace,
            n2_client=gnb1_n2, air_client=gnb1_air, require_ciphering=True,
            auto_capability_enquiry=True, auto_meas_config=True,
        )
        gnb1_pdu = GnbPduController(n2_client=gnb1_n2, rrc_conn=gnb1_rrc, gnb_ip="127.0.0.2", clock=clock, trace_callback=_on_trace)
        gnb1_n3 = GnbN3Client(gnb_ip="127.0.0.2", port=2152, gnb_pdu=gnb1_pdu, clock=clock, trace_callback=_on_trace)
        await gnb1_n3.start()
        gnb1_pdu.n3_client = gnb1_n3
        gnb1_rrc.pdu_controller = gnb1_pdu

        # 5. Connect gNB2 (PCI=2, auto_meas_config=True, NO Xn peer to gNB1)
        gnb2_n2 = GnbN2Client(gnb_id=2, local_ip="127.0.0.3", amf_ip=AMF_DEFAULT_IP, amf_port=AMF_DEFAULT_PORT, clock=clock, trace_callback=_on_trace)
        assert await gnb2_n2.setup() is True
        gnb2_air = AirClient(entity_id="gnb2", entity_type="gnb", air_port=air_port, pci=2, local_clock=clock)
        gnb2_air.connect()
        gnb2_rrc = GnbRrcConnController(
            cell_id="gnb2", clock=clock, pci=2, ip="127.0.0.3", trace_callback=_on_trace,
            n2_client=gnb2_n2, air_client=gnb2_air, require_ciphering=True,
            auto_capability_enquiry=True, auto_meas_config=True,
        )
        gnb2_pdu = GnbPduController(n2_client=gnb2_n2, rrc_conn=gnb2_rrc, gnb_ip="127.0.0.3", clock=clock, trace_callback=_on_trace)
        gnb2_n3 = GnbN3Client(gnb_ip="127.0.0.3", port=2152, gnb_pdu=gnb2_pdu, clock=clock, trace_callback=_on_trace)
        await gnb2_n3.start()
        gnb2_pdu.n3_client = gnb2_n3
        gnb2_rrc.pdu_controller = gnb2_pdu

        # 6. Start periodic broadcasters
        bc1 = GnbBroadcaster(cell_id="gnb1", clock=clock, pci=1, tac=1, broadcast_callback=lambda ev: gnb1_air.send(ev), trace_callback=_on_trace)
        bc2 = GnbBroadcaster(cell_id="gnb2", clock=clock, pci=2, tac=2, broadcast_callback=lambda ev: gnb2_air.send(ev), trace_callback=_on_trace)
        bc1.start()
        bc2.start()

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
        ue_pdu = UePduManager(ue_rrc=ue_rrc, ue_nas=ue_rrc.nas, clock=clock)

        try:
            # 8. UE Initial Registration to gNB1
            ue_rrc.start_connection(preamble_index=16)
            for _ in range(200):
                if ue_rrc.state == STATE_RRC_CONNECTED and ue_rrc.fgmm_state == "5GMM-REGISTERED":
                    break
                await asyncio.sleep(0.01)
                clock.advance_by(20)

            assert ue_rrc.state == STATE_RRC_CONNECTED
            c_rnti = ue_rrc.c_rnti
            pdu_id = 1

            # 9. Establish PDU Session
            ue_pdu.initiate_establishment(pdu_session_id=pdu_id, dnn="internet")
            for _ in range(200):
                if pdu_id in ue_pdu.sessions and ue_pdu.sessions[pdu_id].state == "ACTIVE":
                    break
                await asyncio.sleep(0.01)
                clock.advance_by(20)

            assert pdu_id in ue_pdu.sessions and ue_pdu.sessions[pdu_id].state == "ACTIVE"

            # 10. Initial Ping before N2 Handover
            for _ in range(50):
                smf_sess = list(smf.sessions.values())[0] if smf.sessions else None
                if smf_sess and (getattr(smf_sess, "gnb_teid_dl", None) or 0) > 0:
                    break
                await asyncio.sleep(0.01)
                clock.advance_by(20)

            ue_pdu.send_ping(pdu_session_id=pdu_id, dst_ip=DN_DEFAULT_IP, ident=1, seq=1, payload=b"ping-pre-n2ho")
            for _ in range(50):
                if any(p["icmp"]["payload"] == b"ping-pre-n2ho" for p in ue_pdu.received_pings):
                    break
                await asyncio.sleep(0.01)
                clock.advance_by(20)

            assert any(p["icmp"]["payload"] == b"ping-pre-n2ho" for p in ue_pdu.received_pings), "Ping before N2 HO must succeed"

            # Verify UE automatically received meas_config via auto_meas_config
            for _ in range(50):
                if ue_rrc.meas_config is not None:
                    break
                await asyncio.sleep(0.01)
                clock.advance_by(20)
            assert ue_rrc.meas_config is not None, "UE must receive meas_config via auto_meas_config"

            # 11. Move UE towards gNB2 to trigger Event A3 MeasurementReport
            # Since gNB1 has no Xn peer to gNB2, MeasurementReport triggers automatic N2 Handover via AMF
            ue_air.update_position(190.0, 0.0)

            total_sent = 0
            for step in range(1, 101):
                total_sent += 1
                ue_pdu.send_ping(pdu_session_id=pdu_id, dst_ip=DN_DEFAULT_IP, ident=200, seq=step, payload=f"n2ho-ping-{step}".encode())
                clock.advance_by(20)
                await asyncio.sleep(0.01)
                if ue_rrc.pci == 2:
                    break

            assert ue_rrc.pci == 2, "UE must have transitioned to target PCI=2 via automatic N2 Handover"

            # Wait for HandoverNotify -> SMF -> UPF PFCP Session Modification to update DL FAR to gNB2 (127.0.0.3)
            smf_sess = None
            for _ in range(50):
                smf_sess = list(smf.sessions.values())[0] if smf.sessions else None
                if (
                    smf_sess
                    and smf_sess.gnb_ip == "127.0.0.3"
                    and smf_n4.sessions.get(smf_sess.cp_seid, {}).get("gnb_ip") == "127.0.0.3"
                ):
                    break
                clock.advance_by(20)
                await asyncio.sleep(0.01)

            assert (
                smf_sess
                and smf_sess.gnb_ip == "127.0.0.3"
                and smf_n4.sessions.get(smf_sess.cp_seid, {}).get("gnb_ip") == "127.0.0.3"
            ), "N2 Handover must update SMF and UPF DL FAR gNB IP to gNB2 (127.0.0.3)"

            # 12. Ping succeeds after N2 Handover
            ue_pdu.send_ping(pdu_session_id=pdu_id, dst_ip=DN_DEFAULT_IP, ident=2, seq=2, payload=b"ping-post-n2ho")
            for _ in range(50):
                if any(p["icmp"]["payload"] == b"ping-post-n2ho" for p in ue_pdu.received_pings):
                    break
                await asyncio.sleep(0.01)
                clock.advance_by(20)

            assert any(p["icmp"]["payload"] == b"ping-post-n2ho" for p in ue_pdu.received_pings), "Ping after N2 HO must succeed"

        finally:
            bc1.stop()
            bc2.stop()
            gnb1_rrc.stop()
            gnb2_rrc.stop()
            ue_rrc.stop()
            ue_air.close()
            gnb1_air.close()
            gnb2_air.close()
            air_proc.stop()
            await gnb1_n3.stop()
            await gnb2_n3.stop()
            await gnb1_n2.disconnect()
            await gnb2_n2.disconnect()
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
            await asyncio.sleep(0.05)


        return pcapng_path

    pcapng_path = asyncio.run(asyncio.wait_for(_test(), timeout=75.0))

    assert os.path.exists(TSHARK), f"tshark not found at {TSHARK}"
    assert os.path.exists(pcapng_path), f"PCAPNG not found at {pcapng_path}"

    r_mal = subprocess.run([TSHARK, "-n", "-r", pcapng_path, "-Y", "_ws.malformed"], capture_output=True, text=True)
    assert not r_mal.stdout.strip(), f"Found malformed packets in tshark: {r_mal.stdout}"

    res = subprocess.run(
        [TSHARK, "-n", "-r", pcapng_path, "-Y", "ngap", "-T", "fields", "-e", "frame.number", "-e", "_ws.col.Protocol", "-e", "_ws.col.Info"],
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0
    lines = res.stdout.strip().splitlines()
    assert len(lines) >= 6, f"Expected at least 6 NGAP packets on wire, got: {res.stdout}"

    # Verify each N2 handover message independently (strictly no "||") and in ascending frame order
    expected_n2_sequence = [
        "nr-rrc.measurementReport_element",
        "ngap.HandoverRequired_element",
        "ngap.HandoverRequest_element",
        "ngap.HandoverRequestAcknowledge_element",
        "ngap.HandoverCommand_element",
        "ngap.HandoverNotify_element",
        "ngap.UEContextReleaseCommand_element",
    ]
    n2_first_frames = []
    for filt in expected_n2_sequence:
        r_msg = subprocess.run(
            [TSHARK, "-n", "-r", pcapng_path, "-Y", filt, "-T", "fields", "-e", "frame.number"],
            capture_output=True,
            text=True,
        )
        assert r_msg.returncode == 0, f"tshark failed for '{filt}': {r_msg.stderr}"
        frames = [int(f.strip()) for f in r_msg.stdout.strip().splitlines() if f.strip()]
        assert len(frames) >= 1, f"Missing '{filt}' in N2 handover pcap"
        n2_first_frames.append((filt, frames[0]))

    for idx in range(len(n2_first_frames) - 1):
        f1_name, f1_num = n2_first_frames[idx]
        f2_name, f2_num = n2_first_frames[idx + 1]
        assert f1_num < f2_num, (
            f"Out of order N2 handover signaling: {f1_name} (frame {f1_num}) must precede "
            f"{f2_name} (frame {f2_num}). Full sequence: {n2_first_frames}"
        )
