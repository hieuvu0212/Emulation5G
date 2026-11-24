"""Integration Test for 5G NSA EN-DC (Option 3x) over Real Sockets (T10.1).

Covers end-to-end signaling and user plane data forwarding:
1. MeNB (LTE eNB, PCI=1, 127.0.0.20) attached to EPC (MME 127.0.0.21, SGW 127.0.0.22, PGW 127.0.0.23, HSS).
2. SgNB (en-gNB, PCI=10, 127.0.0.2) connected to MeNB via X2 TCP and to SGW via S1-U UDP (port 2152).
3. UE attaches to LTE MeNB (Default EPS Bearer EBI=5, IP 10.45.0.2).
4. MeNB triggers SgNB Addition:
   - X2AP SgNBAdditionRequest (proc 27) -> SgNB
   - SgNB allocates S1-U DL TEID 5001 and replies X2AP SgNBAdditionRequestAcknowledge (proc 27)
   - MeNB sends LTE RRCConnectionReconfiguration (SCG DRB2) to UE via AirProcess
   - UE configures EN-DC and replies LTE RRCConnectionReconfigurationComplete
   - MeNB sends X2AP SgNBReconfigurationComplete (proc 28) to SgNB
   - MeNB sends S1AP E-RABModificationIndication (proc 50) to MME (modifying EBI 5 DL to SgNB: TEID 5001)
   - MME modifies SGW DL path via GTPv2-C Modify Bearer and replies S1AP E-RABModificationConfirm (proc 50)
5. Inject IPv4 UDP DL data on SGi:
   - SGW encapsulates in GTPv1-U with TEID 5001 and sends to SgNB (127.0.0.2:2152)
   - SgNB forwards payload via AirProcess to UE
   - UE receives DL packet on DRB2
6. Wireshark/tshark validation:
   - 0 malformed frames
   - Ascending order: SgNBAdditionRequest < SgNBAdditionRequestAck < RRCConnectionReconfiguration < SgNBReconfigurationComplete < E-RABModificationIndication < E-RABModificationConfirm < GTP-U DL Data.
"""

from __future__ import annotations

import asyncio
import os
import socket
import struct
import subprocess
from typing import Any, Dict, List, Optional

import pytest

from emu5g.collector.pcapng import PcapNGWriter
from emu5g.epc.enb import EnbNode
from emu5g.epc.engnb import EnGnbNode
from emu5g.epc.hss import HssNode
from emu5g.epc.mme import MmeNode
from emu5g.epc.pgw import PgwNode
from emu5g.epc.sgw import SgwNode
from emu5g.epc.ue import Ue4gNode
from emu5g.radio.air import AirProcess, LocalClock

TSHARK = r"D:\Tools\Wireshark\tshark.exe"


def _free_port(host: str = "127.0.0.1") -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind((host, 0))
        return s.getsockname()[1]


def _build_ipv4_udp_packet(src_ip: str, dst_ip: str, src_port: int, dst_port: int, payload: bytes) -> bytes:
    """Build a valid IPv4 + UDP datagram with header checksum."""
    udp_len = 8 + len(payload)
    total_len = 20 + udp_len
    ip_hdr = struct.pack(
        "!BBHHHBBH4s4s",
        0x45,
        0,
        total_len,
        0x1234,
        0x4000,
        64,
        17,
        0,
        socket.inet_aton(src_ip),
        socket.inet_aton(dst_ip),
    )
    s = 0
    for i in range(0, len(ip_hdr), 2):
        s += (ip_hdr[i] << 8) + ip_hdr[i + 1]
    while s >> 16:
        s = (s & 0xFFFF) + (s >> 16)
    csum = (~s) & 0xFFFF
    ip_hdr = ip_hdr[:10] + struct.pack("!H", csum) + ip_hdr[12:]
    udp_hdr = struct.pack("!HHHH", src_port, dst_port, udp_len, 0)
    return ip_hdr + udp_hdr + payload


def _tshark_query(pcap_path: str, display_filter: str) -> List[int]:
    cmd = [
        TSHARK,
        "-r",
        pcap_path,
        "-o",
        "nas-eps.null_decipher:FALSE",
        "-Y",
        display_filter,
        "-T",
        "fields",
        "-e",
        "frame.number",
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    frames: List[int] = []
    for line in res.stdout.strip().splitlines():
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
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    malformed = res.stdout.strip()
    assert not malformed, f"Found malformed frames in {pcap_path}:\n{malformed}"


def test_t10_1_endc_option_3x_real_stack(tmp_path) -> None:
    """E2E Test: 5G NSA EN-DC Option 3x SgNB Addition & SGi DL Data Forwarding over real sockets."""
    pcap_path = str(tmp_path / "t10_1_endc_real_stack.pcapng")

    async def _run() -> None:
        clock = LocalClock()
        writer = PcapNGWriter(pcap_path)

        def _on_trace(event: Dict[str, Any]) -> None:
            writer.write_event(event)

        air_proc: Optional[AirProcess] = None
        hss: Optional[HssNode] = None
        pgw: Optional[PgwNode] = None
        sgw: Optional[SgwNode] = None
        mme: Optional[MmeNode] = None
        menb: Optional[EnbNode] = None
        sgnb: Optional[EnGnbNode] = None
        ue4g: Optional[Ue4gNode] = None
        sgi_sock: Optional[socket.socket] = None

        try:
            air_port = _free_port("127.0.0.1")
            air_proc = AirProcess(host="127.0.0.1", port=air_port, clock=clock)
            air_proc.start()

            imsi = "001010000000001"
            k = bytes.fromhex("000102030405060708090a0b0c0d0e0f")
            opc = bytes.fromhex("000102030405060708090a0b0c0d0e0f")

            # 1. Start EPC Core Nodes
            hss = HssNode(s6a_port=0, hss_id=1, trace_callback=_on_trace, local_clock=clock)
            hss.register_subscriber(imsi=imsi, k=k, opc=opc, sqn=32)
            await hss.start()

            pgw = PgwNode(
                ip="127.0.0.23",
                s5c_port=0,
                s5u_port=0,
                trace_callback=_on_trace,
                local_clock=clock,
            )
            await pgw.start()

            # SgNB S1-U port (2152)
            sgnb_s1u_port = 2152
            sgw = SgwNode(
                ip="127.0.0.22",
                s11_port=0,
                s1u_port=0,
                sgi_port=0,
                enb_s1u_port=sgnb_s1u_port,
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

            # 2. Start MeNB (LTE eNB, PCI=1)
            menb = EnbNode(
                ip="127.0.0.20",
                s1ap_port=0,
                x2ap_port=0,
                s1u_port=0,
                cell_id=1,
                enb_id=1,
                mme_ip=mme.ip,
                mme_s1ap_port=mme.s1ap_port,
                trace_callback=_on_trace,
                local_clock=clock,
            )
            menb.prefer_s1_handover = False
            await menb.start()
            menb.setup_air(air_port=air_port, local_clock=clock)
            await menb.connect_mme()

            # 3. Start SgNB (en-gNB, PCI=10, 127.0.0.2)
            sgnb = EnGnbNode(
                ip="127.0.0.2",
                x2_port=0,
                s1u_port=sgnb_s1u_port,
                cell_id=10,
                trace_callback=_on_trace,
                local_clock=clock,
            )
            await sgnb.start()
            sgnb.setup_air(air_port=air_port, local_clock=clock)

            # Connect MeNB to SgNB via X2AP TCP
            await menb.connect_x2(peer_pci=10, peer_ip=sgnb.ip, peer_port=sgnb.x2_port)

            # 4. Start UE & Perform Initial Attach to MeNB
            ue4g = Ue4gNode(
                imsi=imsi,
                k=k,
                opc=opc,
                sqn=32,
                pci=1,
                air_port=air_port,
                enable_full_attach=True,
                trace_callback=_on_trace,
                local_clock=clock,
            )
            await ue4g.start_attach()

            for _ in range(100):
                await asyncio.sleep(0.03)
                clock.advance_by(10)
                if ue4g.state == "ATTACHED" and ue4g.allocated_ip == "10.45.0.2":
                    break

            assert ue4g.state == "ATTACHED", f"UE failed attach: state={ue4g.state}"
            assert ue4g.allocated_ip == "10.45.0.2"

            # 5. Trigger EN-DC SgNB Addition via X2AP
            await menb.trigger_sgnb_addition(enb_ue_id=1, sgnb_pci=10, sgw_ip=sgw.ip, sgw_teid=1001)

            for _ in range(120):
                await asyncio.sleep(0.03)
                clock.advance_by(10)
                if sgnb.scg_active and ue4g.endc_active and menb.endc_established:
                    break

            assert sgnb.scg_active is True, "SgNB SCG is not active"
            assert ue4g.endc_active is True, "UE EN-DC is not active"
            assert menb.endc_established is True, "MeNB EN-DC is not established"

            # 6. Inject Downlink IPv4 UDP Data from SGi towards UE (Option 3x: SGW -> SgNB -> UE)
            test_payload = b"HELLO_5G_NSA_ENDC_OPTION_3X_DL_DATA"
            dl_ipv4 = _build_ipv4_udp_packet(
                src_ip="8.8.8.8",
                dst_ip=ue4g.allocated_ip,
                src_port=5300,
                dst_port=5301,
                payload=test_payload,
            )
            sgi_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sgi_sock.sendto(dl_ipv4, (sgw.ip, sgw.sgi_port))

            for _ in range(80):
                await asyncio.sleep(0.03)
                clock.advance_by(10)
                if sgnb.dl_packets_forwarded >= 1 and ue4g.endc_dl_received:
                    break

            assert sgnb.dl_packets_forwarded >= 1, "SgNB did not receive/forward DL packet"
            assert ue4g.endc_dl_received is True, "UE did not receive DL packet over Air"
            assert any(test_payload in p for p in ue4g.received_dl_packets), "Payload mismatch"

        finally:
            if sgi_sock:
                sgi_sock.close()
            if ue4g:
                ue4g.stop()
            if sgnb:
                await sgnb.stop()
            if menb:
                await menb.stop()
            if mme:
                await mme.stop()
            if sgw:
                await sgw.stop()
            if pgw:
                await pgw.stop()
            if hss:
                await hss.stop()
            if air_proc:
                air_proc.stop()
            clock.close()
            writer.close()

    asyncio.run(_run())

    # 7. Wireshark / tshark validation
    assert os.path.exists(TSHARK), f"tshark not found at {TSHARK}"
    _tshark_check_zero_malformed(pcap_path)

    # Separate checks for each message
    f_sgnb_req = _tshark_query(pcap_path, "x2ap.procedureCode == 27 && x2ap.initiatingMessage_element")
    assert len(f_sgnb_req) >= 1, "Missing X2AP SgNBAdditionRequest"

    f_sgnb_ack = _tshark_query(pcap_path, "x2ap.procedureCode == 27 && x2ap.successfulOutcome_element")
    assert len(f_sgnb_ack) >= 1, "Missing X2AP SgNBAdditionRequestAcknowledge"

    f_rrc_recfg = _tshark_query(pcap_path, "lte-rrc.rrcConnectionReconfiguration_element")
    assert len(f_rrc_recfg) >= 1, "Missing LTE RRCConnectionReconfiguration"

    f_sgnb_cmp = _tshark_query(pcap_path, "x2ap.procedureCode == 28")
    assert len(f_sgnb_cmp) >= 1, "Missing X2AP SgNBReconfigurationComplete"

    f_s1_mod_ind = _tshark_query(pcap_path, "s1ap.procedureCode == 50 && s1ap.initiatingMessage_element")
    assert len(f_s1_mod_ind) >= 1, "Missing S1AP E-RABModificationIndication"

    f_s1_mod_conf = _tshark_query(pcap_path, "s1ap.procedureCode == 50 && s1ap.successfulOutcome_element")
    assert len(f_s1_mod_conf) >= 1, "Missing S1AP E-RABModificationConfirm"

    f_gtpu_dl = _tshark_query(pcap_path, "gtp.teid == 0x00001389")
    assert len(f_gtpu_dl) >= 1, "Missing GTP-U DL Data (TEID 5001)"

    # Strictly ascending frame order check
    assert (
        f_sgnb_req[0]
        < f_sgnb_ack[0]
        < f_rrc_recfg[-1]
        < f_sgnb_cmp[0]
        < f_s1_mod_ind[0]
        < f_s1_mod_conf[0]
        < f_gtpu_dl[0]
    ), f"Order violation: req={f_sgnb_req[0]}, ack={f_sgnb_ack[0]}, rrc={f_rrc_recfg[-1]}, cmp={f_sgnb_cmp[0]}, ind={f_s1_mod_ind[0]}, conf={f_s1_mod_conf[0]}, gtp={f_gtpu_dl[0]}"
