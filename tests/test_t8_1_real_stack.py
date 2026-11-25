"""Integration tests for Task T8.1: 5G VoNR & QoS Flow 5QI 1 over Real Sockets (Story 8).

Verifies full end-to-end 5G VoNR over real AirProcess, TCP NGAP, HTTP SBI (N5/N7/N11/Namf_Comm), UDP N4/PFCP, and UDP SIP:
1. Real 5G SA Initial Registration + IMS PDU Session Establishment (DNN "ims", QFI=1, 5QI=9).
2. Real UDP SIP IMS registration to P-CSCF: REGISTER -> 401 -> REGISTER -> 200 OK.
3. SIP INVITE -> P-CSCF calls PCF N5 (POST /npcf-policyauthorization/v1/app-sessions) -> PCF calls SMF SM Policy Notify
   -> SMF sends PFCP Session Modification Request (Create QER/PDR/FAR QFI=2, GBR=64kbps) over UDP N4 to UPF
   and HTTP Namf_Comm N1N2MessageTransfer -> NGAP PDUSessionResourceModifyRequest (proc 26, QosFlowAddOrModifyRequestList 5QI=1, QFI=2)
   -> NR RRCReconfiguration (DRB2, QFI=2, 5QI=1) + NAS PDU Session Modification Command (0xcb, IE 0x79 5QI=1)
   -> UE sets up DRB2 -> NR RRCReconfigurationComplete + NAS PDU Session Modification Complete (0xcc)
   -> NGAP PDUSessionResourceModifyResponse -> SIP 183/PRACK/UPDATE/180/200/ACK.
4. SIP BYE -> P-CSCF calls PCF DELETE app-session -> SMF sends PFCP Session Modification Request (Remove QER/PDR/FAR QFI=2)
   + NGAP PDUSessionResourceModifyRequest (QosFlowToReleaseList) -> NR RRCReconfiguration (drb-ToReleaseList=[2])
   + NAS PDU Session Modification Command (Delete Rule) -> UE releases DRB2 (drb2_active == False).
5. Wireshark / tshark unconditional validation with zero malformed packets, independent filters (no '||'),
   and strictly ascending frame.number order.
"""

from __future__ import annotations

import asyncio
import os
import socket
import subprocess
from typing import Any, Dict, List, Optional

from emu5g.amf.n2 import AmfN2Server
from emu5g.amf.pdu import AmfPduController
from emu5g.ausf.ue_auth import AusfServer
from emu5g.collector.pcapng import PcapNGWriter
from emu5g.common.simclock import LocalClock
from emu5g.epc.pcscf import PcscfNode
from emu5g.epc.sip import SipUeClient, UePduTransport
from emu5g.gnb.n2 import GnbN2Client
from emu5g.gnb.n3 import GnbN3Client
from emu5g.gnb.pdu import GnbPduController
from emu5g.gnb.rrc_conn import GnbRrcConnController
from emu5g.pcf.sbi import PcfServer
from emu5g.radio.air import AirClient, AirProcess
from emu5g.smf.ip_pool import IpPool
from emu5g.smf.n4 import SmfN4Client
from emu5g.smf.sbi import SmfServer
from emu5g.udm.ueau import UdmServer
from emu5g.ue.pdu import UePduManager
from emu5g.ue.rrc_conn import STATE_RRC_CONNECTED, UeRrcConnController
from emu5g.ue.usim import Usim
from emu5g.upf.n3 import UpfN3Server
from emu5g.upf.n4 import UpfN4Server

TSHARK = r"D:\Tools\Wireshark\tshark.exe"


def _free_port(host: str = "127.0.0.1") -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind((host, 0))
        return s.getsockname()[1]


def _free_udp_port(host: str = "127.0.0.1") -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.bind((host, 0))
        return s.getsockname()[1]


def _tshark_query(pcap_path: str, filter_str: str) -> List[int]:
    cmd = [
        TSHARK,
        "-r",
        pcap_path,
        "-Y",
        filter_str,
        "-T",
        "fields",
        "-e",
        "frame.number",
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    frames: List[int] = []
    for line in res.stdout.strip().split("\n"):
        for token in line.strip().split():
            try:
                frames.append(int(token))
            except ValueError:
                pass
    return sorted(frames)


def _tshark_check_zero_malformed(pcap_path: str) -> None:
    cmd = [
        TSHARK,
        "-r",
        pcap_path,
        "-Y",
        "_ws.malformed",
        "-T",
        "fields",
        "-e",
        "frame.number",
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    out = res.stdout.strip()
    assert out == "", f"Malformed frames detected by tshark: {out}"


def test_t8_1_5g_vonr_and_qos_flow_5qi1_real_sockets(tmp_path) -> None:
    """E2E 5G VoNR SIP signaling + QoS Flow 5QI=1 (QFI=2, DRB2) setup & release over real sockets."""
    pcap_path = str(tmp_path / "t8_1_vonr_real.pcapng")

    async def _run() -> None:
        clock = LocalClock()
        writer = PcapNGWriter(pcap_path)

        def _on_trace(event: Dict[str, Any]) -> None:
            writer.write_event(event)

        udm: Optional[UdmServer] = None
        ausf: Optional[AusfServer] = None
        pcf: Optional[PcfServer] = None
        amf: Optional[AmfN2Server] = None
        amf_pdu: Optional[AmfPduController] = None
        upf_n4: Optional[UpfN4Server] = None
        upf_n3: Optional[UpfN3Server] = None
        smf_n4: Optional[SmfN4Client] = None
        smf: Optional[SmfServer] = None
        air_proc: Optional[AirProcess] = None
        gnb_n2: Optional[GnbN2Client] = None
        gnb_n3: Optional[GnbN3Client] = None
        gnb_air: Optional[AirClient] = None
        gnb_rrc: Optional[GnbRrcConnController] = None
        ue_air: Optional[AirClient] = None
        ue_rrc: Optional[UeRrcConnController] = None
        pcscf: Optional[PcscfNode] = None
        sip_client: Optional[SipUeClient] = None

        try:
            # 1. Start Core NFs (UDM, AUSF, PCF, AMF, UPF N4, SMF) on dynamic ports
            udm_port = _free_port("127.0.0.9")
            ausf_port = _free_port("127.0.0.8")
            amf_port = _free_port("127.0.0.5")
            smf_port = _free_port("127.0.0.4")

            udm = UdmServer(host="127.0.0.9", port=udm_port, subscribers_path="data/subscribers.yaml")
            await udm.start()

            ausf = AusfServer(host="127.0.0.8", port=ausf_port, udm_url=f"http://127.0.0.9:{udm_port}")
            await ausf.start()

            pcf = PcfServer(host="127.0.0.9", port=0, clock=clock, trace_callback=_on_trace)
            await pcf.start()

            amf = AmfN2Server(
                ip="127.0.0.5",
                port=amf_port,
                clock=clock,
                ausf_url=f"http://127.0.0.8:{ausf_port}",
                trace_callback=_on_trace,
                auto_smc=True,
                auto_ics=True,
                auto_accept=True,
            )
            await amf.start()

            amf_pdu = AmfPduController(
                n2_server=amf,
                smf_url=f"http://127.0.0.4:{smf_port}",
                trace_callback=_on_trace,
                host="127.0.0.5",
                port=0,
            )
            await amf_pdu.start()
            amf.pdu_controller = amf_pdu

            upf_n4 = UpfN4Server(ip="127.0.0.7", port=0, clock=clock, trace_callback=_on_trace)
            await upf_n4.start()

            upf_n3 = UpfN3Server(
                ip="127.0.0.7",
                port=0,
                n6_port=0,
                upf_n4=upf_n4,
                clock=clock,
                trace_callback=_on_trace,
            )
            await upf_n3.start()

            smf_n4 = SmfN4Client(
                smf_ip="127.0.0.4",
                smf_port=0,
                upf_ip="127.0.0.7",
                upf_port=upf_n4.port,
                clock=clock,
                trace_callback=_on_trace,
            )
            await smf_n4.start()

            ip_pool = IpPool(network="10.45.0.0/16")
            smf = SmfServer(
                host="127.0.0.4",
                port=smf_port,
                ip_pool=ip_pool,
                n4_client=smf_n4,
                amf_url=amf_pdu.url,
                pcf_url=pcf.url,
                clock=clock,
                trace_callback=_on_trace,
            )
            await smf.start()

            # 2. Start AirProcess & gNodeB
            air_port = _free_port("127.0.0.1")
            air_proc = AirProcess(host="127.0.0.1", port=air_port, clock=clock)
            air_proc.start()

            gnb_n2 = GnbN2Client(
                gnb_id=1,
                local_ip="127.0.0.2",
                amf_ip="127.0.0.5",
                amf_port=amf_port,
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
            gnb_n3 = GnbN3Client(
                gnb_ip="127.0.0.2",
                port=0,
                upf_port=upf_n3.port,
                gnb_pdu=gnb_pdu,
                clock=clock,
                trace_callback=_on_trace,
            )
            await gnb_n3.start()
            upf_n3.gnb_port = gnb_n3.port
            gnb_pdu.n3_client = gnb_n3
            gnb_rrc.pdu_controller = gnb_pdu

            # 3. Start P-CSCF linked to PCF HTTP N5 SBI for 5G VoNR
            pcscf = PcscfNode(
                ip="127.0.0.26",
                sip_udp_port=0,
                sip_tcp_port=0,
                rx_port=0,
                pcf_url=pcf.url,
                trace_callback=_on_trace,
                local_clock=clock,
            )
            await pcscf.start()

            # 4. Start UE & execute 5G Registration + IMS PDU Session Establishment
            ue_air = AirClient(entity_id="ue1", entity_type="ue", air_port=air_port, pci=1, local_clock=clock)
            ue_air.connect()
            usim = Usim(supi="imsi-001010000000001", subscribers_path="data/subscribers.yaml")
            ue_rrc = UeRrcConnController(
                ue_id="ue1",
                clock=clock,
                air_client=ue_air,
                usim=usim,
                trace_callback=_on_trace,
            )
            ue_pdu = UePduManager(ue_rrc=ue_rrc, ue_nas=ue_rrc.nas, clock=clock, trace_callback=_on_trace)

            await asyncio.sleep(0.1)
            ue_rrc.start_connection(preamble_index=16)

            for _ in range(100):
                await asyncio.sleep(0.03)
                clock.advance_by(10)
                if ue_rrc.state == STATE_RRC_CONNECTED and ue_rrc.nas.state == "5GMM-REGISTERED":
                    break

            assert ue_rrc.state == STATE_RRC_CONNECTED
            assert ue_rrc.nas.state == "5GMM-REGISTERED"

            # Establish IMS PDU Session (QFI=1, 5QI=9)
            ue_pdu.initiate_establishment(pdu_session_id=1, dnn="ims", s_nssai=1, pti=1)
            for _ in range(100):
                await asyncio.sleep(0.03)
                clock.advance_by(10)
                sess = ue_pdu.sessions.get(1)
                if sess and sess.state == "ACTIVE" and sess.drb_id == 1:
                    break

            sess = ue_pdu.sessions.get(1)
            assert sess is not None and sess.state == "ACTIVE", "IMS PDU Session not active"
            assert sess.ue_ip == "10.45.0.2"

            # 5. UE SIP Registration over real UDP to P-CSCF
            sip_client = SipUeClient(
                imsi="001010000000001",
                ue_ip=sess.ue_ip,
                trace_callback=_on_trace,
                local_clock=clock,
                transport=UePduTransport(ue_pdu=ue_pdu, pdu_session_id=1),
            )
            await sip_client.start(pcscf.ip, pcscf.sip_udp_port)
            sip_client.register()

            for _ in range(80):
                await asyncio.sleep(0.03)
                clock.advance_by(10)
                if sip_client.sip_registered:
                    break
            assert sip_client.sip_registered is True, "UE failed SIP registration on 5G VoNR"

            # 6. UE initiates VoNR Call -> SIP INVITE -> PCF N5 -> SMF -> UPF & AMF -> NGAP/NAS/RRC -> DRB2
            sip_client.start_call(called_user="001010000000002")

            for _ in range(150):
                await asyncio.sleep(0.03)
                clock.advance_by(10)
                smf_sess = smf.find_session("imsi-001010000000001", 1)
                if sip_client.call_connected and sess.drb2_active and smf_sess and smf_sess.five_qi == 1 and smf_sess.qos_flow_modified:
                    break

            assert sess.drb2_active is True, "Dedicated DRB2 (5QI 1) not configured on UE"
            assert sip_client.call_connected is True, "VoNR SIP call did not connect"
            smf_sess = smf.find_session("imsi-001010000000001", 1)
            assert smf_sess is not None and smf_sess.five_qi == 1 and smf_sess.qfi == 2
            assert 2 in smf_sess.added_qfis
            upf_sess = upf_n4.sessions[smf_sess.up_seid]
            assert 2 in upf_sess.qers and upf_sess.qers[2].qfi == 2

            # 7. UE terminates VoNR Call -> SIP BYE -> PCF DELETE -> SMF PFCP Remove & RRC drb-ToReleaseList -> DRB2 released
            sip_client.end_call()
            for _ in range(120):
                await asyncio.sleep(0.03)
                clock.advance_by(10)
                if sip_client.call_closed and not sess.drb2_active and smf_sess.five_qi == 9 and (2 not in upf_sess.qers):
                    break
            assert sip_client.call_closed is True, "VoNR SIP call did not close cleanly"
            assert sess.drb2_active is False, "Dedicated DRB2 should be released after SIP BYE"
            assert smf_sess.five_qi == 9 and smf_sess.qfi == 1
            assert 2 not in upf_sess.qers

        finally:
            if sip_client:
                sip_client.stop()
            if pcscf:
                await pcscf.stop()
            if gnb_rrc:
                gnb_rrc.stop()
            if ue_rrc and hasattr(ue_rrc, "nas") and ue_rrc.nas:
                ue_rrc.nas.cancel_all_timers()
            if ue_air:
                ue_air.close()
            if gnb_air:
                gnb_air.close()
            if gnb_n3:
                await gnb_n3.stop()
            if gnb_n2:
                await gnb_n2.disconnect()
            if air_proc:
                air_proc.stop()
            if smf:
                await smf.stop()
            if smf_n4:
                await smf_n4.stop()
            if amf_pdu:
                await amf_pdu.stop()
            if upf_n3:
                await upf_n3.stop()
            if upf_n4:
                await upf_n4.stop()
            if pcf:
                await pcf.stop()
            if amf:
                await amf.stop()
            if ausf:
                await ausf.stop()
            if udm:
                await udm.stop()
            clock.close()
            writer.close()

    asyncio.run(_run())

    # 8. Wireshark / tshark unconditional validation (zero malformed, independent filters)
    assert os.path.exists(TSHARK), f"tshark not found at {TSHARK}"
    _tshark_check_zero_malformed(pcap_path)

    f_gtp_sip = _tshark_query(pcap_path, "gtp && sip")
    assert len(f_gtp_sip) >= 6, f"Expected SIP over GTP-U (N3 User Plane): {f_gtp_sip}"

    f_reg = _tshark_query(pcap_path, 'sip.CSeq.method == "REGISTER"')
    assert len(f_reg) >= 2
    f_401 = _tshark_query(pcap_path, "sip.Status-Code == 401")
    assert len(f_401) >= 1
    f_200_reg = _tshark_query(pcap_path, 'sip.Status-Code == 200 && sip.CSeq.method == "REGISTER"')
    assert len(f_200_reg) >= 1
    f_inv = _tshark_query(pcap_path, 'sip.CSeq.method == "INVITE"')
    assert len(f_inv) >= 1

    f_pfcp_qfi2 = _tshark_query(pcap_path, "pfcp.msg_type == 52 && pfcp.qfi_value == 2")
    assert len(f_pfcp_qfi2) >= 1, f"Missing PFCP Session Modification Create QFI=2: {f_pfcp_qfi2}"

    f_pfcp_mod = _tshark_query(pcap_path, "pfcp.msg_type == 52")
    assert len(f_pfcp_mod) >= 2, f"Missing PFCP Session Modification Requests (add + remove): {f_pfcp_mod}"

    f_ngap_5qi1 = _tshark_query(pcap_path, "ngap.procedureCode == 26 && ngap.fiveQI == 1")
    assert len(f_ngap_5qi1) >= 1, f"Missing NGAP PDUSessionResourceModifyRequest with 5QI=1: {f_ngap_5qi1}"

    f_nas_5qi1 = _tshark_query(pcap_path, "nas-5gs.sm.5qi == 1")
    assert len(f_nas_5qi1) >= 1, f"Missing NAS 5GSM 5QI=1: {f_nas_5qi1}"

    f_rrc_reconf = _tshark_query(pcap_path, "nr-rrc.rrcReconfiguration_element")
    assert len(f_rrc_reconf) >= 3, f"Expected SRB2/DRB1 + DRB2 add + DRB2 release: {f_rrc_reconf}"

    f_rrc_cmp = _tshark_query(pcap_path, "nr-rrc.rrcReconfigurationComplete_element")
    assert len(f_rrc_cmp) >= 3, f"Missing NR RRCReconfigurationComplete: {f_rrc_cmp}"

    f_ngap_mod_res = _tshark_query(pcap_path, "ngap.procedureCode == 26 && ngap.successfulOutcome_element")
    assert len(f_ngap_mod_res) >= 2, f"Missing NGAP PDUSessionResourceModifyResponse: {f_ngap_mod_res}"

    f_nas_mod_cmp = _tshark_query(pcap_path, "nas_5gs.sm.message_type == 0xcc")
    assert len(f_nas_mod_cmp) >= 2, f"Missing NAS PDU Session Modification Complete: {f_nas_mod_cmp}"

    f_200_inv = _tshark_query(pcap_path, 'sip.Status-Code == 200 && sip.CSeq.method == "INVITE"')
    assert len(f_200_inv) >= 1
    f_bye = _tshark_query(pcap_path, 'sip.CSeq.method == "BYE"')
    assert len(f_bye) >= 1

    f_rrc_rel_drb = _tshark_query(pcap_path, "nr-rrc.drb_ToReleaseList")
    assert len(f_rrc_rel_drb) >= 1, f"Missing NR RRC drb-ToReleaseList on SIP BYE: {f_rrc_rel_drb}"

    # Strictly ascending frame order verification including all queried frame sets
    assert f_gtp_sip[0] <= f_reg[0]
    assert (
        f_reg[0]
        < f_401[0]
        < f_200_reg[0]
        < f_inv[0]
        < f_pfcp_qfi2[0]
        < f_ngap_5qi1[0]
        < f_nas_5qi1[0]
        < f_rrc_reconf[-2]
        < f_rrc_cmp[-2]
        < f_ngap_mod_res[0]
        < f_nas_mod_cmp[0]
        < f_200_inv[0]
        < f_bye[0]
        < f_pfcp_mod[-1]
        < f_rrc_rel_drb[-1]
        < f_rrc_cmp[-1]
        < f_ngap_mod_res[-1]
        < f_nas_mod_cmp[-1]
    )
    assert f_rrc_reconf[-1] == f_rrc_rel_drb[-1]
