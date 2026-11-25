"""Integration tests for Task T10.1: 5G NSA EN-DC (Option 3x) over Real Sockets.

Verifies:
1. 4G Initial Attach on MeNB -> MeNB sends Event B1-NR MeasurementConfig -> UE moves near SgNB
   -> UE autonomously triggers Event B1 NR MeasurementReport (measResultNeighCellListNR-r15)
   -> MeNB derives S-KgNB (TS 33.401 Annex G.2) + builds CG-ConfigInfo -> sends X2AP SgNBAdditionRequest
   -> SgNB builds CG-Config + replies X2AP SgNBAdditionRequestAcknowledge
   -> MeNB sends LTE RRCConnectionReconfiguration (Rel-15 nr-Config-r15 + sk-Counter-r15)
   -> UE derives matching S-KgNB, configures NR SCG (update_secondary_pci + PRACH_MSG1), replies RRCConnectionReconfigurationComplete
   -> MeNB sends X2AP SgNBReconfigurationComplete to SgNB and S1AP E-RABModificationIndication to MME
   -> MME updates SGW over UDP S11 ModifyBearerRequest and replies E-RABModificationConfirm.
2. End-to-end User Plane downlink split bearer delivery:
   Test injects real IPv4/UDP packet at PGW SGi socket -> PGW wraps S5-U GTP-U -> SGW forwards
   S1-U GTP-U (TEID 5001 = 0x1389) to EnGnbNode -> EnGnbNode sends over AirProcess to UE secondary_pci
   -> Ue4gNode receives DL IPv4 payload matching injected packet.
3. Wireshark / tshark verification:
   - Unconditional D:\\Tools\\Wireshark\\tshark.exe execution (fails if missing).
   - Zero malformed packets (_ws.malformed == 0) with -o nas-eps.null_decipher:FALSE.
   - Zero SCTP CRC32c errors (sctp.checksum.status == 0).
   - Independent single-message filters with strictly ascending frame numbers.
"""

from __future__ import annotations

import asyncio
import socket
import subprocess
from typing import Any, Dict, List, Optional

from tests.helpers import wait_until
from emu5g.collector.pcapng import PcapNGWriter
from emu5g.common.simclock import LocalClock
from emu5g.epc.enb import EnbNode
from emu5g.epc.engnb import EnGnbNode
from emu5g.epc.hss import HssNode
from emu5g.epc.mme import MmeNode
from emu5g.epc.pgw import PgwNode
from emu5g.epc.sgw import SgwNode
from emu5g.epc.ue import Ue4gNode
from emu5g.radio.air import AirProcess
from emu5g.ue.ip import IP_PROTO_UDP, build_ipv4_packet, build_udp_datagram

TSHARK = r"D:\Tools\Wireshark\tshark.exe"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _tshark_query(pcap_path: str, filter_str: str) -> List[int]:
    """Run independent single-message tshark filter and return matching frame numbers."""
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
    for line in res.stdout.splitlines():
        line = line.strip()
        if line:
            frames.append(int(line))
    return frames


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
        "-e",
        "_ws.malformed",
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    assert res.stdout.strip() == "", f"Malformed frames detected by tshark: {res.stdout.strip()}"


def _tshark_check_sctp_crc(pcap_path: str) -> None:
    cmd = [
        TSHARK,
        "-r",
        pcap_path,
        "-o",
        "sctp.checksum:crc32c",
        "-Y",
        "sctp.checksum.status == 0",
        "-T",
        "fields",
        "-e",
        "frame.number",
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    assert res.stdout.strip() == "", f"SCTP CRC32c error frames: {res.stdout.strip()}"


def test_1_endc_option3x_real_sockets(tmp_path) -> None:
    """Autonomous EN-DC Option 3x setup via Event B1 + PGW SGi -> SGW -> SgNB -> UE DL traffic."""
    pcap_path = str(tmp_path / "endc_option3x_real.pcapng")

    async def _run() -> None:
        writer = PcapNGWriter(pcap_path)
        clock = LocalClock()
        air_proc: Optional[AirProcess] = None
        pgw: Optional[PgwNode] = None
        sgw: Optional[SgwNode] = None
        hss: Optional[HssNode] = None
        mme: Optional[MmeNode] = None
        menb: Optional[EnbNode] = None
        sgnb: Optional[EnGnbNode] = None
        ue4g: Optional[Ue4gNode] = None

        def _on_trace(event: Dict[str, Any]) -> None:
            writer.write_event(event)

        try:
            air_port = _free_port()
            air_proc = AirProcess(
                port=air_port,
                clock=clock,
                config={
                    "rach": {"ra_response_window_ms": 100},
                    "cells": {
                        "enb1": {"pci": 1, "position": [0.0, 0.0], "p_tx_dbm": 46.0},
                        "gnb10": {"pci": 10, "position": [500.0, 0.0], "p_tx_dbm": 46.0},
                    },
                },
            )
            air_proc.start()

            # 1. Start Core Network NFs (PGW with SGi ingress, SGW, HSS, MME)
            pgw = PgwNode(
                s5c_port=0,
                s5u_port=0,
                gx_port=0,
                sgi_port=0,
                pgw_id=1,
                trace_callback=_on_trace,
                local_clock=clock,
            )
            await pgw.start()

            sgw = SgwNode(
                s11_port=0,
                s1u_port=0,
                pgw_ip=pgw.ip,
                pgw_s5c_port=pgw.s5c_port,
                pgw_s5u_port=pgw.s5u_port,
                trace_callback=_on_trace,
                local_clock=clock,
            )
            await sgw.start()
            pgw.sgw_s5u_port = sgw.s1u_port

            hss = HssNode(ip="127.0.0.21", s6a_port=0)
            await hss.start()

            imsi = "001010000000001"
            k = bytes.fromhex("465b5ce8b199b49faa5f0a2ee238a6bc")
            opc = bytes.fromhex("cd63cb71954a9f4e48a5994e37a02baf")
            hss.register_subscriber(imsi=imsi, k=k, opc=opc, sqn=32)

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

            # 2. Start EnGnbNode (SgNB PCI=10, dynamic S1-U port) and EnbNode (MeNB PCI=1, Event B1 enabled)
            sgnb = EnGnbNode(
                ip="127.0.0.2",
                x2_port=0,
                s1u_port=0,
                cell_id=10,
                trace_callback=_on_trace,
                local_clock=clock,
                position=(500.0, 0.0),
            )
            await sgnb.start()
            sgnb.setup_air(air_port=air_port, local_clock=clock)
            sgw.enb_s1u_port = sgnb.s1u_port

            menb = EnbNode(
                ip="127.0.0.20",
                s1ap_port=0,
                x2ap_port=0,
                s1u_port=0,
                enb_id=1,
                cell_id=1,
                mme_ip=mme.ip,
                mme_s1ap_port=mme.s1ap_port,
                trace_callback=_on_trace,
                local_clock=clock,
                enable_endc=True,
                endc_sgnb_pci=10,
                b1_threshold_rsrp=80,
                auto_broadcast=True,
                position=(0.0, 0.0),
            )
            await menb.start()
            menb.setup_air(air_port=air_port, local_clock=clock)
            await menb.connect_mme()
            await menb.connect_x2(peer_pci=10, peer_ip=sgnb.ip, peer_port=sgnb.x2_port)

            # 3. Start UE near MeNB (500m from SgNB so initial NR RSRP is below B1 threshold) and Attach
            ue4g = Ue4gNode(
                imsi=imsi,
                k=k,
                opc=opc,
                air_port=air_port,
                pci=1,
                trace_callback=_on_trace,
                local_clock=clock,
                enable_full_attach=True,
                position=(10.0, 0.0),
            )
            await ue4g.start_attach()

            await wait_until(lambda: ue4g.state == "ATTACHED" and ue4g.b1_meas_config_active, clock, step_ms=10, timeout_ms=1200)

            assert ue4g.state == "ATTACHED"
            assert ue4g.b1_meas_config_active
            assert ue4g.allocated_ip == "10.45.0.2"
            assert not ue4g.endc_active

            # 4. Move UE near SgNB via AirProcess to autonomously trigger Event B1 NR MeasurementReport
            ue4g.update_position(490.0, 0.0)

            await wait_until(
                lambda: (
                    ue4g.endc_active
                    and sgnb.scg_active
                    and menb.endc_established
                    and any(s.get("enb_s1u_ip") == sgnb.ip for s in sgw.sessions.values())
                ),
                clock,
                step_ms=10,
                timeout_ms=1200,
            )

            assert ue4g.endc_active, "UE did not activate EN-DC SCG"
            assert sgnb.scg_active, "SgNB did not complete EN-DC setup"
            assert menb.endc_established, "MeNB did not finish EN-DC setup"
            assert ue4g.s_kgnb is not None and len(ue4g.s_kgnb) == 32
            assert sgnb.s_kgnb == ue4g.s_kgnb, "UE and SgNB S-KgNB must match (TS 33.401 Annex G.2)"

            # Verify SGW tunnel was switched to SgNB S1-U TEID 5001 via E-RABModificationIndication -> ModifyBearerRequest
            mme_ue_id, _ = next(
                (uid, c) for uid, c in mme.ue_contexts.items() if c.get("imsi") == imsi
            )
            sgw_teid = sgw.mme_teid_to_sgw_teid[mme_ue_id]
            assert sgw.sessions[sgw_teid]["enb_s1u_ip"] == sgnb.ip
            assert sgw.sessions[sgw_teid]["enb_s1u_teid"] == sgnb.allocated_s1u_teid

            # 5. Inject real IPv4/UDP downlink packet at PGW SGi -> S5-U -> SGW -> S1-U -> SgNB -> Air -> UE
            test_payload = b"5G-NSA-ENDC-SPLIT-BEARER-DL-DATA"
            udp_pkt = build_udp_datagram(src_port=8080, dst_port=9000, payload=test_payload, src_ip="8.8.8.8", dst_ip=ue4g.allocated_ip)
            ip_pkt = build_ipv4_packet(src_ip="8.8.8.8", dst_ip=ue4g.allocated_ip, proto=IP_PROTO_UDP, payload=udp_pkt)

            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                sock.sendto(ip_pkt, (pgw.ip, pgw.sgi_port))
            finally:
                sock.close()

            await wait_until(lambda: len(ue4g.received_dl_packets) > 0, clock, step_ms=10, timeout_ms=500)

            assert len(ue4g.received_dl_packets) >= 1, "UE did not receive DL packet via EN-DC SCG"
            assert test_payload in ue4g.received_dl_packets[-1]
            assert sgnb.dl_packets_forwarded >= 1

        finally:
            if ue4g:
                ue4g.stop()
            if menb:
                await menb.stop()
            if sgnb:
                await sgnb.stop()
            if mme:
                await mme.stop()
            if hss:
                await hss.stop()
            if sgw:
                await sgw.stop()
            if pgw:
                await pgw.stop()
            if air_proc:
                air_proc.stop()
            writer.close()

    asyncio.run(_run())

    # 6. Tshark Validation (zero malformed, CRC32c clean, independent filters, strictly ascending frames)
    _tshark_check_zero_malformed(pcap_path)
    _tshark_check_sctp_crc(pcap_path)

    f_b1_cfg = _tshark_query(pcap_path, "lte-rrc.eventB1_NR_r15_element")
    f_b1_mr = _tshark_query(pcap_path, "lte-rrc.pci_r15 == 10")
    f_sgnb_req = _tshark_query(pcap_path, "x2ap.SgNBAdditionRequest_element")
    f_sgnb_ack = _tshark_query(pcap_path, "x2ap.SgNBAdditionRequestAcknowledge_element")
    f_rrc_endc = _tshark_query(pcap_path, "lte-rrc.nr_SecondaryCellGroupConfig_r15")
    f_rrc_cmp = _tshark_query(pcap_path, "lte-rrc.rrcConnectionReconfigurationComplete_element")
    f_sgnb_cmp = _tshark_query(pcap_path, "x2ap.SgNBReconfigurationComplete_element")
    f_mod_ind = _tshark_query(pcap_path, "s1ap.E_RABModificationIndication_element")
    f_mod_conf = _tshark_query(pcap_path, "s1ap.E_RABModificationConfirm_element")
    f_gtpu_dl = _tshark_query(pcap_path, "gtp.teid == 0x00001389")

    assert f_b1_cfg, "Missing B1-NR MeasConfig RRCConnectionReconfiguration"
    assert f_b1_mr, "Missing B1-NR MeasurementReport with pci-r15 == 10"
    assert f_sgnb_req, "Missing X2AP SgNBAdditionRequest"
    assert f_sgnb_ack, "Missing X2AP SgNBAdditionRequestAcknowledge"
    assert f_rrc_endc, "Missing RRCConnectionReconfiguration nr-SecondaryCellGroupConfig-r15"
    assert f_rrc_cmp, "Missing RRCConnectionReconfigurationComplete"
    assert f_sgnb_cmp, "Missing X2AP SgNBReconfigurationComplete"
    assert f_mod_ind, "Missing S1AP E-RABModificationIndication"
    assert f_mod_conf, "Missing S1AP E-RABModificationConfirm"
    assert f_gtpu_dl, "Missing DL GTP-U packet with SgNB TEID 0x00001389 (5001)"

    assert (
        f_b1_cfg[0]
        < f_b1_mr[0]
        < f_sgnb_req[0]
        < f_sgnb_ack[0]
        < f_rrc_endc[0]
        < f_rrc_cmp[-1]
        < f_sgnb_cmp[0]
        < f_mod_ind[0]
        < f_mod_conf[0]
        < f_gtpu_dl[0]
    ), (
        f"Out-of-order EN-DC frames: b1_cfg={f_b1_cfg}, b1_mr={f_b1_mr}, "
        f"sgnb_req={f_sgnb_req}, sgnb_ack={f_sgnb_ack}, rrc_endc={f_rrc_endc}, "
        f"rrc_cmp={f_rrc_cmp}, sgnb_cmp={f_sgnb_cmp}, mod_ind={f_mod_ind}, "
        f"mod_conf={f_mod_conf}, gtpu={f_gtpu_dl}"
    )
