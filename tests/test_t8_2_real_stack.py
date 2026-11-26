"""Integration tests for Task T8.2: 5G to 4G EPS Fallback over Real Sockets (Story 8).

Verifies full end-to-end EPS Fallback from 5G SA to 4G EPC over real AirProcess,
TCP NGAP, HTTP SBI (N5/N7/N11/Namf_Comm), UDP N4/PFCP, GTP-U (N3/S1-U/S5-U),
UDP GTPv2-C N26, TCP S1AP, Diameter Rx/Gx, GTPv2-C, and User-Plane UDP SIP:
1. Redirection fallback: Real 5G UP SIP INVITE -> P-CSCF N5 -> PCF -> SMF -> NGAP
   PDUSessionResourceModifyRequest (5QI 1) -> gNB responds PDUSessionResourceModifyResponse
   (ims-voice-eps-fallback-or-rat-fallback-triggered) and sends NR RRCRelease
   (eutra EARFCN 1850) -> DualModeUe autonomously attaches to 4G eNB (PCI 2)
   -> 4G UP SIP REGISTER/INVITE -> VoLTE QCI 1 call -> BYE.
2. Inter-RAT Handover fallback: Real 5G UP SIP INVITE -> NGAP HandoverRequired
   (fivegs-to-eps) -> AMF N26 ForwardRelocationRequest -> MME -> S1AP HandoverRequest
   -> eNB HandoverRequestAcknowledge -> AMF HandoverCommand -> DualModeUe completes
   handover -> S1AP HandoverNotify -> 4G UP SIP VoLTE QCI 1 call -> BYE.
3. Unconditional Wireshark / tshark validation with zero malformed packets,
   independent filters (no '||'), and strictly ascending frame.number order.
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
from tests.helpers import wait_until
from emu5g.collector.pcapng import PcapNGWriter
from emu5g.common.simclock import LocalClock
from emu5g.epc.enb import EnbNode
from emu5g.epc.hss import HssNode
from emu5g.epc.mme import MmeNode
from emu5g.epc.pcrf import PcrfNode
from emu5g.epc.pcscf import PcscfNode
from emu5g.epc.pgw import PgwNode
from emu5g.epc.sgw import SgwNode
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
from emu5g.ue.dual_mode import DualModeUe
from emu5g.upf.n3 import UpfN3Server
from emu5g.upf.n4 import UpfN4Server

TSHARK = r"D:\Tools\Wireshark\tshark.exe"


def _free_port(host: str = "127.0.0.1") -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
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


async def _run_eps_fallback_scenario(
    pcap_path: str,
    fallback_mode: str,
) -> None:
    """Start unified 5G SA + 4G EPC stack and drive EPS fallback purely from UE SIP INVITE."""
    clock = LocalClock()
    writer = PcapNGWriter(pcap_path)

    def _on_trace(event: Dict[str, Any]) -> None:
        writer.write_event(event)

    imsi = "001010000000001"
    k = bytes.fromhex("000102030405060708090a0b0c0d0e0f")
    opc = bytes.fromhex("000102030405060708090a0b0c0d0e0f")

    air_proc: Optional[AirProcess] = None
    hss: Optional[HssNode] = None
    pgw: Optional[PgwNode] = None
    sgw: Optional[SgwNode] = None
    mme: Optional[MmeNode] = None
    enb: Optional[EnbNode] = None
    pcrf: Optional[PcrfNode] = None
    pcscf: Optional[PcscfNode] = None

    udm: Optional[UdmServer] = None
    ausf: Optional[AusfServer] = None
    pcf: Optional[PcfServer] = None
    amf: Optional[AmfN2Server] = None
    amf_pdu: Optional[AmfPduController] = None
    upf_n4: Optional[UpfN4Server] = None
    upf_n3: Optional[UpfN3Server] = None
    smf_n4: Optional[SmfN4Client] = None
    smf: Optional[SmfServer] = None
    gnb_n2: Optional[GnbN2Client] = None
    gnb_n3: Optional[GnbN3Client] = None
    gnb_air: Optional[AirClient] = None
    gnb_rrc: Optional[GnbRrcConnController] = None
    ue: Optional[DualModeUe] = None

    try:
        air_port = _free_port("127.0.0.1")
        air_proc = AirProcess(
            host="127.0.0.1",
            port=air_port,
            clock=clock,
            config={"rach": {"ra_response_window_ms": 100}},
        )
        air_proc.start()

        # 1. Start 4G EPC + PCF/P-CSCF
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
            pgw_s5u_port=pgw.s5u_port,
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
            n26_port=0 if fallback_mode == "handover" else None,
            trace_callback=_on_trace,
            local_clock=clock,
        )
        await mme.start()

        enb = EnbNode(
            sgw_s1u_port=sgw.s1u_port,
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
        sgw.enb_s1u_port = enb.s1u_port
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

        pcf = PcfServer(host="127.0.0.9", port=0, clock=clock, trace_callback=_on_trace)
        await pcf.start()

        pcscf = PcscfNode(
            ip="127.0.0.26",
            sip_udp_port=0,
            sip_tcp_port=0,
            rx_port=0,
            pcrf_ip=pcrf.ip,
            pcrf_rx_port=pcrf.rx_port,
            pcf_url=pcf.url,
            trace_callback=_on_trace,
            local_clock=clock,
        )
        await pcscf.start()

        # 2. Start 5G SA Core
        udm_port = _free_port("127.0.0.9")
        ausf_port = _free_port("127.0.0.8")
        amf_port = _free_port("127.0.0.5")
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
            mme_n26_ip=mme.ip if fallback_mode == "handover" else None,
            mme_n26_port=mme.n26_port if fallback_mode == "handover" else None,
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

        # 3. Start gNodeB (PCI 1) configured for EPS Fallback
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
            eps_fallback_mode=fallback_mode,
            redirect_earfcn=1850,
            target_enb_pci=2,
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

        # 4. DualModeUe attaches on 5G SA, registers IMS SIP over 5G UP, and initiates voice call
        ue = DualModeUe(
            imsi=imsi,
            k=k,
            opc=opc,
            air_port=air_port,
            clock=clock,
            sqn=32,
            nr_pci=1,
            earfcn_pci_map={1850: 2},
            enable_full_attach=True,
            trace_callback=_on_trace,
        )

        await asyncio.sleep(0.02)
        ue_ip = await ue.start_5g(dnn="ims")
        assert ue_ip == "10.45.0.2"

        await ue.register_sip(pcscf.ip, pcscf.sip_udp_port)

        # User initiates voice call over 5G -> N5 -> SMF -> 5QI=1 Mod Req -> gNB triggers EPS Fallback
        ue.start_call(called_user="001010000000002")

        await wait_until(lambda: ue.active_rat == "EUTRA" and ue.call_connected, clock, step_ms=10, timeout_ms=3000)

        if fallback_mode == "redirection":
            assert ue.redirection_triggered is True, "UE did not receive RRCRelease Redirection"
            assert ue.ue5g_rrc.redirected_carrier_info is not None
            assert ue.ue5g_rrc.redirected_carrier_info.get("earfcn") == 1850
        else:
            assert ue.handover_triggered is True, "UE did not complete Inter-RAT Handover"

        assert ue.active_rat == "EUTRA"
        assert ue.ue4g is not None and ue.ue4g.state == "ATTACHED"
        assert ue.call_connected is True

        # End VoLTE call cleanly (SIP BYE -> Diameter Rx/Gx -> Delete Bearer)
        ue.end_call(called_user="001010000000002")
        mme_ue_id = next(uid for uid, c in mme.ue_contexts.items() if c.get("imsi") == imsi)
        await wait_until(
            lambda: (
                ue.call_closed
                and not ue.ue4g.dedicated_bearer_active
                and (6 not in mme.ue_contexts[mme_ue_id].get("bearers", {}))
            ),
            clock,
            step_ms=10,
            timeout_ms=1200,
        )
        assert ue.call_closed is True
        assert ue.ue4g.dedicated_bearer_active is False
        assert 6 not in mme.ue_contexts[mme_ue_id].get("bearers", {})

    finally:
        if ue:
            await ue.stop()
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


def test_t8_2_eps_fallback_redirection_real_sockets(tmp_path) -> None:
    """E2E EPS Fallback via RRCRelease Redirection from 5G SA to 4G EPC over real sockets."""
    pcap_path = str(tmp_path / "t8_2_fallback_redirection_real.pcapng")
    asyncio.run(_run_eps_fallback_scenario(pcap_path, "redirection"))

    assert os.path.exists(TSHARK), f"tshark not found at {TSHARK}"
    _tshark_check_zero_malformed(pcap_path)

    f_5g_reg_acc = _tshark_query(pcap_path, "nas_5gs.mm.message_type == 0x42")
    assert len(f_5g_reg_acc) >= 1, "Missing 5G Registration Accept"

    f_gtp_sip = _tshark_query(pcap_path, "gtp && sip")
    assert len(f_gtp_sip) >= 6, f"Expected SIP over GTP-U (5G + 4G UP): {f_gtp_sip}"

    f_ngap_mod_req = _tshark_query(pcap_path, "ngap.procedureCode == 26 && ngap.initiatingMessage_element")
    assert len(f_ngap_mod_req) >= 1, "Missing NGAP PDUSessionResourceModifyRequest"

    f_ngap_mod_rsp = _tshark_query(pcap_path, "ngap.procedureCode == 26 && ngap.successfulOutcome_element && ngap.radioNetwork == 36")
    assert len(f_ngap_mod_rsp) >= 1, "Missing NGAP PDUSessionResourceModifyResponse with cause ims-voice-eps-fallback-or-rat-fallback-triggered (36)"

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

    f_bye = _tshark_query(pcap_path, 'sip.CSeq.method == "BYE"')
    assert len(f_bye) >= 1, "Missing SIP BYE"

    assert (
        f_5g_reg_acc[0]
        < f_gtp_sip[0]
        < f_ngap_mod_req[0]
        < f_ngap_mod_rsp[0]
        < f_nr_rel[0]
        < f_lte_req[0]
        < f_s1_init[0]
        < f_s1_erab[0]
        < f_sip_200[0]
        < f_bye[0]
    )


def test_t8_2_eps_fallback_handover_real_sockets(tmp_path) -> None:
    """E2E EPS Fallback via Inter-RAT Handover (N26 + S1) from 5G SA to 4G EPC over real sockets."""
    pcap_path = str(tmp_path / "t8_2_fallback_handover_real.pcapng")
    asyncio.run(_run_eps_fallback_scenario(pcap_path, "handover"))

    assert os.path.exists(TSHARK), f"tshark not found at {TSHARK}"
    _tshark_check_zero_malformed(pcap_path)

    f_gtp_sip = _tshark_query(pcap_path, "gtp && sip")
    assert len(f_gtp_sip) >= 6, f"Expected SIP over GTP-U (5G + 4G UP): {f_gtp_sip}"

    f_ngap_mod_req = _tshark_query(pcap_path, "ngap.procedureCode == 26 && ngap.initiatingMessage_element")
    assert len(f_ngap_mod_req) >= 1, "Missing NGAP PDUSessionResourceModifyRequest"

    f_ngap_mod_rsp = _tshark_query(pcap_path, "ngap.procedureCode == 26 && ngap.successfulOutcome_element && ngap.radioNetwork == 36")
    assert len(f_ngap_mod_rsp) >= 1, "Missing NGAP PDUSessionResourceModifyResponse with cause ims-voice-eps-fallback-or-rat-fallback-triggered (36)"

    f_ho_rqd = _tshark_query(pcap_path, "ngap.procedureCode == 12 && ngap.initiatingMessage_element")
    assert len(f_ho_rqd) >= 1, "Missing NGAP HandoverRequired"

    f_fr_req = _tshark_query(pcap_path, "gtpv2.message_type == 133")
    assert len(f_fr_req) >= 1, "Missing GTPv2-C Forward Relocation Request on N26"

    f_ho_req = _tshark_query(pcap_path, "s1ap.procedureCode == 1 && s1ap.initiatingMessage_element")
    assert len(f_ho_req) >= 1, "Missing S1AP HandoverRequest"

    f_ho_ack = _tshark_query(pcap_path, "s1ap.procedureCode == 1 && s1ap.successfulOutcome_element")
    assert len(f_ho_ack) >= 1, "Missing S1AP HandoverRequestAcknowledge"

    f_fr_rsp = _tshark_query(pcap_path, "gtpv2.message_type == 134")
    assert len(f_fr_rsp) >= 1, "Missing GTPv2-C Forward Relocation Response on N26"

    f_ho_cmd = _tshark_query(pcap_path, "ngap.procedureCode == 12 && ngap.successfulOutcome_element")
    assert len(f_ho_cmd) >= 1, "Missing NGAP HandoverCommand"

    f_mob_nr = _tshark_query(pcap_path, "nr-rrc.mobilityFromNRCommand_element")
    assert len(f_mob_nr) >= 1, "Missing NR RRC MobilityFromNRCommand"

    f_lte_cmp = _tshark_query(pcap_path, "lte-rrc.rrcConnectionReconfigurationComplete_element")
    assert len(f_lte_cmp) >= 1, "Missing LTE RRCConnectionReconfigurationComplete"

    f_ho_not = _tshark_query(pcap_path, "s1ap.procedureCode == 2")
    assert len(f_ho_not) >= 1, "Missing S1AP HandoverNotify"

    f_fr_cmp = _tshark_query(pcap_path, "gtpv2.message_type == 135")
    assert len(f_fr_cmp) >= 1, "Missing GTPv2-C Forward Relocation Complete Notification"

    f_fr_ack = _tshark_query(pcap_path, "gtpv2.message_type == 136")
    assert len(f_fr_ack) >= 1, "Missing GTPv2-C Forward Relocation Complete Acknowledge"

    f_s1_erab = _tshark_query(pcap_path, "s1ap.procedureCode == 5")
    assert len(f_s1_erab) >= 1, "Missing S1AP E-RABSetupRequest for VoLTE QCI 1"

    f_sip_200 = _tshark_query(pcap_path, 'sip.Status-Code == 200 && sip.CSeq.method == "INVITE"')
    assert len(f_sip_200) >= 1, "Missing SIP 200 OK for INVITE"

    f_bye = _tshark_query(pcap_path, 'sip.CSeq.method == "BYE"')
    assert len(f_bye) >= 1, "Missing SIP BYE"

    f_erab_rel = _tshark_query(pcap_path, "s1ap.procedureCode == 7")
    assert len(f_erab_rel) >= 1, "Missing S1AP E-RABReleaseCommand"

    f_del_br_rsp = _tshark_query(pcap_path, "gtpv2.message_type == 100")
    assert len(f_del_br_rsp) >= 1, "Missing GTPv2-C Delete Bearer Response (100)"

    assert (
        f_gtp_sip[0]
        < f_ngap_mod_req[0]
        < f_ngap_mod_rsp[0]
        < f_ho_rqd[0]
        < f_fr_req[0]
        < f_ho_req[0]
        < f_ho_ack[0]
        < f_fr_rsp[0]
        < f_ho_cmd[0]
        < f_mob_nr[0]
        < f_lte_cmp[0]
        < f_ho_not[0]
        < f_fr_cmp[0]
        < f_fr_ack[0]
        < f_s1_erab[0]
        < f_sip_200[0]
        < f_bye[0]
        < f_erab_rel[0]
        < f_del_br_rsp[0]
    )
