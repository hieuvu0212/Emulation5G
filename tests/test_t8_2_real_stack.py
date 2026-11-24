"""Integration tests for Task T8.2: 5G to 4G EPS Fallback over Real Sockets (Story 8).

Verifies full end-to-end EPS Fallback from 5G SA to 4G EPC over real AirProcess,
TCP NGAP, HTTP SBI, UDP N4/PFCP, TCP N26, TCP S1AP, and UDP SIP:
1. Redirection fallback: 5QI 1 request triggers gNB NR RRCRelease with eutra
   redirectedCarrierInfo (EARFCN 1850) -> UE attaches to 4G eNB (PCI 2) -> VoLTE call.
2. Inter-RAT Handover fallback: 5QI 1 request triggers NGAP HandoverRequired (fivegs-to-eps)
   -> AMF sends ForwardRelocationRequest over real TCP N26 to MME -> S1AP HandoverRequest
   -> eNB HandoverRequestAcknowledge -> AMF HandoverCommand -> UE attaches to 4G eNB
   -> S1AP HandoverNotify -> VoLTE call.
3. Wireshark / tshark unconditional validation with zero malformed packets, independent filters,
   and strictly ascending frame.number order.
"""

from __future__ import annotations

import asyncio
import os
import socket
import subprocess
from typing import Any, Dict, List, Optional
import pytest

from emu5g.amf.n2 import AmfN2Server
from emu5g.amf.pdu import AmfPduController
from emu5g.ausf.ue_auth import AusfServer
from emu5g.collector.pcapng import PcapNGWriter
from emu5g.common.simclock import LocalClock
from emu5g.epc.enb import EnbNode
from emu5g.epc.hss import HssNode
from emu5g.epc.mme import MmeNode
from emu5g.epc.pcrf import PcrfNode
from emu5g.epc.pcscf import PcscfNode
from emu5g.epc.pgw import PgwNode
from emu5g.epc.sgw import SgwNode
from emu5g.epc.ue import Ue4gNode
from emu5g.gnb.n2 import GnbN2Client
from emu5g.gnb.n3 import GnbN3Client
from emu5g.gnb.pdu import GnbPduController
from emu5g.gnb.rrc_conn import GnbRrcConnController
from emu5g.radio.air import AirClient, AirProcess
from emu5g.smf.ip_pool import IpPool
from emu5g.smf.n4 import SmfN4Client
from emu5g.smf.sbi import SmfServer
from emu5g.udm.ueau import UdmServer
from emu5g.ue.pdu import UePduManager
from emu5g.ue.rrc_conn import STATE_RRC_CONNECTED, UeRrcConnController
from emu5g.ue.usim import Usim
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
        "-o",
        "nas-eps.null_decipher:FALSE",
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
        "-o",
        "nas-eps.null_decipher:FALSE",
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


def test_t8_2_eps_fallback_redirection_real_sockets(tmp_path) -> None:
    """E2E EPS Fallback via RRCRelease Redirection from 5G SA to 4G EPC over real sockets."""
    pcap_path = str(tmp_path / "t8_2_fallback_redirection_real.pcapng")

    async def _run() -> None:
        clock = LocalClock()
        writer = PcapNGWriter(pcap_path)

        def _on_trace(event: Dict[str, Any]) -> None:
            writer.write_event(event)

        # 5G SA Core & RAN
        udm: Optional[UdmServer] = None
        ausf: Optional[AusfServer] = None
        amf: Optional[AmfN2Server] = None
        amf_pdu: Optional[AmfPduController] = None
        upf_n4: Optional[UpfN4Server] = None
        smf_n4: Optional[SmfN4Client] = None
        smf: Optional[SmfServer] = None
        air_proc: Optional[AirProcess] = None
        gnb_n2: Optional[GnbN2Client] = None
        gnb_n3: Optional[GnbN3Client] = None
        gnb_air: Optional[AirClient] = None
        gnb_rrc: Optional[GnbRrcConnController] = None
        ue_air: Optional[AirClient] = None
        ue_rrc: Optional[UeRrcConnController] = None

        # 4G EPC
        hss: Optional[HssNode] = None
        pgw: Optional[PgwNode] = None
        sgw: Optional[SgwNode] = None
        mme: Optional[MmeNode] = None
        enb: Optional[EnbNode] = None
        pcrf: Optional[PcrfNode] = None
        pcscf: Optional[PcscfNode] = None
        ue4g: Optional[Ue4gNode] = None

        try:
            # 1. Start Shared AirProcess
            air_port = _free_port("127.0.0.1")
            air_proc = AirProcess(
                host="127.0.0.1",
                port=air_port,
                clock=clock,
                config={"rach": {"ra_response_window_ms": 100}},
            )
            air_proc.start()

            # 2. Start 5G SA Core
            udm_port = _free_port("127.0.0.9")
            ausf_port = _free_port("127.0.0.8")
            amf_port = _free_port("127.0.0.5")
            n4_port = 8805
            smf_port = _free_port("127.0.0.4")

            udm = UdmServer(host="127.0.0.9", port=udm_port, subscribers_path="data/subscribers.yaml")
            await udm.start()

            ausf = AusfServer(host="127.0.0.8", port=ausf_port, udm_url=f"http://127.0.0.9:{udm_port}")
            await ausf.start()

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

            upf_n4 = UpfN4Server(ip="127.0.0.7", port=n4_port, clock=clock, trace_callback=_on_trace)
            await upf_n4.start()

            smf_n4 = SmfN4Client(
                smf_ip="127.0.0.4",
                smf_port=n4_port,
                upf_ip="127.0.0.7",
                upf_port=n4_port,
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
                clock=clock,
                trace_callback=_on_trace,
            )
            await smf.start()

            amf_pdu = AmfPduController(n2_server=amf, smf_url=f"http://127.0.0.4:{smf_port}", trace_callback=_on_trace)
            amf.pdu_controller = amf_pdu
            smf.amf_callback = amf_pdu.handle_n1_n2_message_transfer

            # 3. Start gNodeB (PCI 1) with eps_fallback_mode="redirection"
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
                eps_fallback_mode="redirection",
                redirect_earfcn=1850,
            )
            gnb_pdu = GnbPduController(n2_client=gnb_n2, rrc_conn=gnb_rrc, gnb_ip="127.0.0.2", clock=clock, trace_callback=_on_trace)
            gnb_n3_port = _free_udp_port("127.0.0.2")
            gnb_n3 = GnbN3Client(gnb_ip="127.0.0.2", port=gnb_n3_port, gnb_pdu=gnb_pdu, clock=clock, trace_callback=_on_trace)
            await gnb_n3.start()
            gnb_pdu.n3_client = gnb_n3
            gnb_rrc.pdu_controller = gnb_pdu

            # 4. Start 4G EPC Nodes (eNB on PCI 2, MME, SGW, PGW, HSS, PCRF, P-CSCF)
            imsi = "001010000000001"
            k = bytes.fromhex("000102030405060708090a0b0c0d0e0f")
            opc = bytes.fromhex("000102030405060708090a0b0c0d0e0f")

            hss = HssNode(s6a_port=0, hss_id=1, trace_callback=_on_trace, local_clock=clock)
            hss.register_subscriber(imsi=imsi, k=k, opc=opc, sqn=32)
            await hss.start()

            pgw = PgwNode(ip="127.0.0.23", s5c_port=0, s5u_port=0, gx_port=0, trace_callback=_on_trace, local_clock=clock)
            await pgw.start()

            sgw = SgwNode(
                ip="127.0.0.22",
                s11_port=0,
                s1u_port=0,
                pgw_ip=pgw.ip,
                pgw_s5c_port=pgw.s5c_port,
                trace_callback=_on_trace,
                local_clock=clock,
            )
            await sgw.start()

            mme = MmeNode(
                ip="127.0.0.21",
                s1ap_port=0,
                s11_port=0,
                s6a_port=0,
                mme_id=1,
                hss_ip=hss.ip,
                hss_s6a_port=hss.s6a_port,
                sgw_ip=sgw.ip,
                sgw_s11_port=sgw.s11_port,
                enable_full_attach=True,
                trace_callback=_on_trace,
                local_clock=clock,
            )
            await mme.start()

            enb = EnbNode(
                ip="127.0.0.20",
                s1ap_port=0,
                x2ap_port=0,
                s1u_port=0,
                enb_id=2,
                cell_id=2,
                mme_ip=mme.ip,
                mme_s1ap_port=mme.s1ap_port,
                trace_callback=_on_trace,
                local_clock=clock,
            )
            await enb.start()
            enb.setup_air(air_port=air_port, local_clock=clock)
            await enb.connect_mme()

            pcrf = PcrfNode(
                ip="127.0.0.25",
                gx_port=0,
                rx_port=0,
                pgw_ip=pgw.ip,
                pgw_gx_port=pgw.gx_port,
                trace_callback=_on_trace,
                local_clock=clock,
            )
            await pcrf.start()

            pcscf = PcscfNode(
                ip="127.0.0.26",
                sip_udp_port=0,
                sip_tcp_port=0,
                rx_port=0,
                pcrf_ip=pcrf.ip,
                pcrf_rx_port=pcrf.rx_port,
                trace_callback=_on_trace,
                local_clock=clock,
            )
            await pcscf.start()

            # 5. Start 5G UE & perform 5G SA Registration
            ue_air = AirClient(entity_id="ue1", entity_type="ue", air_port=air_port, pci=1, local_clock=clock)
            ue_air.connect()
            usim = Usim(supi=f"imsi-{imsi}", subscribers_path="data/subscribers.yaml")
            ue_rrc = UeRrcConnController(
                ue_id="ue1",
                clock=clock,
                air_client=ue_air,
                usim=usim,
                trace_callback=_on_trace,
            )
            ue_pdu = UePduManager(ue_rrc=ue_rrc, ue_nas=ue_rrc.nas, clock=clock, trace_callback=_on_trace)

            fallback_triggered = asyncio.Event()

            def _on_ue_fallback(mode: str, info: Dict[str, Any]) -> None:
                if mode == "redirection":
                    fallback_triggered.set()

            ue_rrc.on_eps_fallback_callback = _on_ue_fallback

            await asyncio.sleep(0.1)
            ue_rrc.start_connection(preamble_index=16)

            for _ in range(100):
                await asyncio.sleep(0.03)
                clock.advance_by(10)
                if ue_rrc.state == STATE_RRC_CONNECTED and ue_rrc.nas.state == "5GMM-REGISTERED":
                    break

            assert ue_rrc.state == STATE_RRC_CONNECTED
            assert ue_rrc.nas.state == "5GMM-REGISTERED"

            # Establish default IMS PDU Session (5QI 9)
            ue_pdu.initiate_establishment(pdu_session_id=1, dnn="ims", s_nssai=1, pti=1)
            for _ in range(100):
                await asyncio.sleep(0.03)
                clock.advance_by(10)
                sess = ue_pdu.sessions.get(1)
                if sess and sess.state == "ACTIVE":
                    break

            sess = ue_pdu.sessions.get(1)
            assert sess is not None and sess.state == "ACTIVE"

            # 6. Trigger 5QI 1 QoS Flow Modification -> gNodeB triggers RRCRelease Redirection
            await smf.initiate_modification(f"imsi-{imsi}", 1, qfi=2, five_qi=1, dl_mbps=64, ul_mbps=64)

            for _ in range(60):
                await asyncio.sleep(0.03)
                clock.advance_by(10)
                if fallback_triggered.is_set():
                    break

            assert fallback_triggered.is_set() is True, "UE did not receive RRCRelease Redirection"
            assert ue_rrc.redirected_carrier_info is not None
            assert ue_rrc.redirected_carrier_info.get("earfcn") == 1850

            # 7. UE transitions to 4G EPC (Cell 2) and performs 4G Attach
            ue4g = Ue4gNode(
                imsi=imsi,
                k=k,
                opc=opc,
                sqn=32,
                pci=2,
                air_port=air_port,
                enable_full_attach=True,
                trace_callback=_on_trace,
                local_clock=clock,
            )
            ue4g.connect_air()
            await asyncio.sleep(0.1)
            await ue4g.start_attach()

            for _ in range(120):
                await asyncio.sleep(0.03)
                clock.advance_by(10)
                if ue4g.state == "ATTACHED" and ue4g.drb_active:
                    break

            assert ue4g.state == "ATTACHED"
            assert ue4g.allocated_ip == "10.45.0.2"

            # 8. Start SIP client on 4G and establish VoLTE Call (QCI 1)
            await ue4g.start_sip_client(pcscf.ip, pcscf.sip_udp_port)
            ue4g.start_sip_registration()

            for _ in range(80):
                await asyncio.sleep(0.03)
                clock.advance_by(10)
                if ue4g.sip_registered:
                    break
            assert ue4g.sip_registered is True

            ue4g.start_volte_call(called_user="001010000000002")

            for _ in range(150):
                await asyncio.sleep(0.03)
                clock.advance_by(10)
                if ue4g.call_connected and ue4g.dedicated_bearer_active:
                    break

            assert ue4g.call_connected is True
            assert ue4g.dedicated_bearer_active is True

            # End VoLTE call cleanly
            ue4g.end_volte_call(called_user="001010000000002")
            for _ in range(60):
                await asyncio.sleep(0.03)
                clock.advance_by(10)
                if ue4g.call_closed:
                    break
            assert ue4g.call_closed is True

        finally:
            if ue4g:
                ue4g.stop()
            if pcscf:
                await pcscf.stop()
            if pcrf:
                await pcrf.stop()
            if enb:
                await enb.stop()
            if mme:
                await mme.stop()
            if sgw:
                await sgw.stop()
            if pgw:
                await pgw.stop()
            if hss:
                await hss.stop()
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
            if upf_n4:
                await upf_n4.stop()
            if amf:
                await amf.stop()
            if ausf:
                await ausf.stop()
            if udm:
                await udm.stop()
            clock.close()
            writer.close()

    asyncio.run(_run())

    # 9. Wireshark / tshark validation
    assert os.path.exists(TSHARK), f"tshark not found at {TSHARK}"
    _tshark_check_zero_malformed(pcap_path)

    f_5g_reg_acc = _tshark_query(pcap_path, "nas_5gs.mm.message_type == 0x42")
    assert len(f_5g_reg_acc) >= 1, "Missing 5G Registration Accept"

    f_nr_rel = _tshark_query(pcap_path, "nr-rrc.eutraFrequency == 1850")
    assert len(f_nr_rel) >= 1, "Missing NR RRCRelease with eutraFrequency 1850"

    f_lte_req = _tshark_query(pcap_path, "lte-rrc.rrcConnectionRequest_element")
    assert len(f_lte_req) >= 1, "Missing LTE RRCConnectionRequest"

    f_s1_init = _tshark_query(pcap_path, "s1ap.procedureCode == 12")
    assert len(f_s1_init) >= 1, "Missing S1AP InitialUEMessage"

    f_s1_erab = _tshark_query(pcap_path, "s1ap.procedureCode == 5")
    assert len(f_s1_erab) >= 1, "Missing S1AP E-RABSetupRequest"

    f_sip_200 = _tshark_query(pcap_path, 'sip.Status-Code == 200 && sip.CSeq.method == "INVITE"')
    assert len(f_sip_200) >= 1, "Missing SIP 200 OK for INVITE"

    # Ascending order check
    assert (
        f_5g_reg_acc[0]
        < f_nr_rel[0]
        < f_lte_req[0]
        < f_s1_init[0]
        < f_s1_erab[0]
        < f_sip_200[0]
    )


def test_t8_2_eps_fallback_handover_real_sockets(tmp_path) -> None:
    """E2E EPS Fallback via Inter-RAT Handover (N26 + S1) from 5G SA to 4G EPC over real sockets."""
    pcap_path = str(tmp_path / "t8_2_fallback_handover_real.pcapng")

    async def _run() -> None:
        clock = LocalClock()
        writer = PcapNGWriter(pcap_path)

        def _on_trace(event: Dict[str, Any]) -> None:
            writer.write_event(event)

        # 5G SA Core & RAN
        udm: Optional[UdmServer] = None
        ausf: Optional[AusfServer] = None
        amf: Optional[AmfN2Server] = None
        amf_pdu: Optional[AmfPduController] = None
        upf_n4: Optional[UpfN4Server] = None
        smf_n4: Optional[SmfN4Client] = None
        smf: Optional[SmfServer] = None
        air_proc: Optional[AirProcess] = None
        gnb_n2: Optional[GnbN2Client] = None
        gnb_n3: Optional[GnbN3Client] = None
        gnb_air: Optional[AirClient] = None
        gnb_rrc: Optional[GnbRrcConnController] = None
        ue_air: Optional[AirClient] = None
        ue_rrc: Optional[UeRrcConnController] = None

        # 4G EPC
        hss: Optional[HssNode] = None
        pgw: Optional[PgwNode] = None
        sgw: Optional[SgwNode] = None
        mme: Optional[MmeNode] = None
        enb: Optional[EnbNode] = None
        pcrf: Optional[PcrfNode] = None
        pcscf: Optional[PcscfNode] = None
        ue4g: Optional[Ue4gNode] = None

        try:
            air_port = _free_port("127.0.0.1")
            air_proc = AirProcess(
                host="127.0.0.1",
                port=air_port,
                clock=clock,
                config={"rach": {"ra_response_window_ms": 100}},
            )
            air_proc.start()

            # 1. Start 4G EPC First so MME N26 port is available
            imsi = "001010000000001"
            k = bytes.fromhex("000102030405060708090a0b0c0d0e0f")
            opc = bytes.fromhex("000102030405060708090a0b0c0d0e0f")

            hss = HssNode(s6a_port=0, hss_id=1, trace_callback=_on_trace, local_clock=clock)
            hss.register_subscriber(imsi=imsi, k=k, opc=opc, sqn=32)
            await hss.start()

            pgw = PgwNode(ip="127.0.0.23", s5c_port=0, s5u_port=0, gx_port=0, trace_callback=_on_trace, local_clock=clock)
            await pgw.start()

            sgw = SgwNode(
                ip="127.0.0.22",
                s11_port=0,
                s1u_port=0,
                pgw_ip=pgw.ip,
                pgw_s5c_port=pgw.s5c_port,
                trace_callback=_on_trace,
                local_clock=clock,
            )
            await sgw.start()

            mme = MmeNode(
                ip="127.0.0.21",
                s1ap_port=0,
                s11_port=0,
                s6a_port=0,
                mme_id=1,
                hss_ip=hss.ip,
                hss_s6a_port=hss.s6a_port,
                sgw_ip=sgw.ip,
                sgw_s11_port=sgw.s11_port,
                enable_full_attach=True,
                n26_port=0,  # Real TCP N26 server
                trace_callback=_on_trace,
                local_clock=clock,
            )
            await mme.start()

            enb = EnbNode(
                ip="127.0.0.20",
                s1ap_port=0,
                x2ap_port=0,
                s1u_port=0,
                enb_id=2,
                cell_id=2,
                mme_ip=mme.ip,
                mme_s1ap_port=mme.s1ap_port,
                trace_callback=_on_trace,
                local_clock=clock,
            )
            await enb.start()
            enb.setup_air(air_port=air_port, local_clock=clock)
            await enb.connect_mme()

            pcrf = PcrfNode(
                ip="127.0.0.25",
                gx_port=0,
                rx_port=0,
                pgw_ip=pgw.ip,
                pgw_gx_port=pgw.gx_port,
                trace_callback=_on_trace,
                local_clock=clock,
            )
            await pcrf.start()

            pcscf = PcscfNode(
                ip="127.0.0.26",
                sip_udp_port=0,
                sip_tcp_port=0,
                rx_port=0,
                pcrf_ip=pcrf.ip,
                pcrf_rx_port=pcrf.rx_port,
                trace_callback=_on_trace,
                local_clock=clock,
            )
            await pcscf.start()

            # 2. Start 5G Core with MME N26 connection configured
            udm_port = _free_port("127.0.0.9")
            ausf_port = _free_port("127.0.0.8")
            amf_port = _free_port("127.0.0.5")
            n4_port = 8805
            smf_port = _free_port("127.0.0.4")

            udm = UdmServer(host="127.0.0.9", port=udm_port, subscribers_path="data/subscribers.yaml")
            await udm.start()

            ausf = AusfServer(host="127.0.0.8", port=ausf_port, udm_url=f"http://127.0.0.9:{udm_port}")
            await ausf.start()

            amf = AmfN2Server(
                ip="127.0.0.5",
                port=amf_port,
                clock=clock,
                ausf_url=f"http://127.0.0.8:{ausf_port}",
                trace_callback=_on_trace,
                auto_smc=True,
                auto_ics=True,
                auto_accept=True,
                mme_n26_ip=mme.ip,
                mme_n26_port=mme.n26_port,
            )
            await amf.start()

            upf_n4 = UpfN4Server(ip="127.0.0.7", port=n4_port, clock=clock, trace_callback=_on_trace)
            await upf_n4.start()

            smf_n4 = SmfN4Client(
                smf_ip="127.0.0.4",
                smf_port=n4_port,
                upf_ip="127.0.0.7",
                upf_port=n4_port,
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
                clock=clock,
                trace_callback=_on_trace,
            )
            await smf.start()

            amf_pdu = AmfPduController(n2_server=amf, smf_url=f"http://127.0.0.4:{smf_port}", trace_callback=_on_trace)
            amf.pdu_controller = amf_pdu
            smf.amf_callback = amf_pdu.handle_n1_n2_message_transfer

            # 3. Start gNodeB with eps_fallback_mode="handover" pointing to 4G eNB (PCI 2)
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
                eps_fallback_mode="handover",
                target_enb_pci=2,
            )
            gnb_pdu = GnbPduController(n2_client=gnb_n2, rrc_conn=gnb_rrc, gnb_ip="127.0.0.2", clock=clock, trace_callback=_on_trace)
            gnb_n3_port = _free_udp_port("127.0.0.2")
            gnb_n3 = GnbN3Client(gnb_ip="127.0.0.2", port=gnb_n3_port, gnb_pdu=gnb_pdu, clock=clock, trace_callback=_on_trace)
            await gnb_n3.start()
            gnb_pdu.n3_client = gnb_n3
            gnb_rrc.pdu_controller = gnb_pdu

            # 4. Start 5G UE & perform 5G SA Registration
            ue_air = AirClient(entity_id="ue1", entity_type="ue", air_port=air_port, pci=1, local_clock=clock)
            ue_air.connect()
            usim = Usim(supi=f"imsi-{imsi}", subscribers_path="data/subscribers.yaml")
            ue_rrc = UeRrcConnController(
                ue_id="ue1",
                clock=clock,
                air_client=ue_air,
                usim=usim,
                trace_callback=_on_trace,
            )
            ue_pdu = UePduManager(ue_rrc=ue_rrc, ue_nas=ue_rrc.nas, clock=clock, trace_callback=_on_trace)

            # Setup 4G UE instance ready for handover completion
            ue4g = Ue4gNode(
                imsi=imsi,
                k=k,
                opc=opc,
                sqn=32,
                pci=1,  # starts on source, will move to target
                air_port=air_port,
                enable_full_attach=True,
                trace_callback=_on_trace,
                local_clock=clock,
            )
            ue4g.connect_air()

            ho_completed = asyncio.Event()

            def _on_ue_fallback_ho(mode: str, info: Dict[str, Any]) -> None:
                if mode == "handover":
                    target_pci = info.get("target_pci", 2)
                    ue4g.complete_interrat_handover(target_pci=target_pci)
                    ho_completed.set()

            ue_rrc.on_eps_fallback_callback = _on_ue_fallback_ho

            await asyncio.sleep(0.1)
            ue_rrc.start_connection(preamble_index=16)

            for _ in range(100):
                await asyncio.sleep(0.03)
                clock.advance_by(10)
                if ue_rrc.state == STATE_RRC_CONNECTED and ue_rrc.nas.state == "5GMM-REGISTERED":
                    break

            assert ue_rrc.state == STATE_RRC_CONNECTED
            assert ue_rrc.nas.state == "5GMM-REGISTERED"

            # Establish IMS PDU Session (5QI 9)
            ue_pdu.initiate_establishment(pdu_session_id=1, dnn="ims", s_nssai=1, pti=1)
            for _ in range(100):
                await asyncio.sleep(0.03)
                clock.advance_by(10)
                sess = ue_pdu.sessions.get(1)
                if sess and sess.state == "ACTIVE":
                    break

            sess = ue_pdu.sessions.get(1)
            assert sess is not None and sess.state == "ACTIVE"

            # 5. Trigger 5QI 1 QoS Flow Modification -> triggers HandoverRequired (fivegs-to-eps)
            await smf.initiate_modification(f"imsi-{imsi}", 1, qfi=2, five_qi=1, dl_mbps=64, ul_mbps=64)

            for _ in range(200):
                await asyncio.sleep(0.03)
                clock.advance_by(10)
                if ho_completed.is_set():
                    break

            assert ho_completed.is_set() is True, "UE did not complete Inter-RAT Handover"
            assert ue4g.state == "ATTACHED"

            # Give a few ticks for eNB to send HandoverNotify to MME
            for _ in range(30):
                await asyncio.sleep(0.03)
                clock.advance_by(10)

            # 6. UE establishes VoLTE call on 4G
            await ue4g.start_sip_client(pcscf.ip, pcscf.sip_udp_port)
            ue4g.start_sip_registration()

            for _ in range(80):
                await asyncio.sleep(0.03)
                clock.advance_by(10)
                if ue4g.sip_registered:
                    break
            assert ue4g.sip_registered is True

            ue4g.start_volte_call(called_user="001010000000002")

            for _ in range(150):
                await asyncio.sleep(0.03)
                clock.advance_by(10)
                if ue4g.call_connected and ue4g.dedicated_bearer_active:
                    break

            assert ue4g.call_connected is True
            assert ue4g.dedicated_bearer_active is True

            ue4g.end_volte_call(called_user="001010000000002")
            for _ in range(60):
                await asyncio.sleep(0.03)
                clock.advance_by(10)
                if ue4g.call_closed:
                    break
            assert ue4g.call_closed is True

        finally:
            if ue4g:
                ue4g.stop()
            if pcscf:
                await pcscf.stop()
            if pcrf:
                await pcrf.stop()
            if enb:
                await enb.stop()
            if mme:
                await mme.stop()
            if sgw:
                await sgw.stop()
            if pgw:
                await pgw.stop()
            if hss:
                await hss.stop()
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
            if upf_n4:
                await upf_n4.stop()
            if amf:
                await amf.stop()
            if ausf:
                await ausf.stop()
            if udm:
                await udm.stop()
            clock.close()
            writer.close()

    asyncio.run(_run())

    # 7. Wireshark / tshark validation
    assert os.path.exists(TSHARK), f"tshark not found at {TSHARK}"
    _tshark_check_zero_malformed(pcap_path)

    f_ho_rqd = _tshark_query(pcap_path, "ngap.procedureCode == 12 && ngap.initiatingMessage_element")
    assert len(f_ho_rqd) >= 1, "Missing NGAP HandoverRequired"

    f_ho_req = _tshark_query(pcap_path, "s1ap.procedureCode == 1 && s1ap.initiatingMessage_element")
    assert len(f_ho_req) >= 1, "Missing S1AP HandoverRequest"

    f_ho_ack = _tshark_query(pcap_path, "s1ap.procedureCode == 1 && s1ap.successfulOutcome_element")
    assert len(f_ho_ack) >= 1, "Missing S1AP HandoverRequestAcknowledge"

    f_ho_cmd = _tshark_query(pcap_path, "ngap.procedureCode == 12 && ngap.successfulOutcome_element")
    assert len(f_ho_cmd) >= 1, "Missing NGAP HandoverCommand"

    f_ho_not = _tshark_query(pcap_path, "s1ap.procedureCode == 2")
    assert len(f_ho_not) >= 1, "Missing S1AP HandoverNotify"

    # Ascending order check
    assert (
        f_ho_rqd[0]
        < f_ho_req[0]
        < f_ho_ack[0]
        < f_ho_cmd[0]
        < f_ho_not[0]
    )
