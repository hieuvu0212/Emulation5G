"""Task T7.3a: Real-Socket 4G ECM-IDLE, S11 DDN, Paging & 4-byte Service Request E2E Test.

Runs the full real-socket EPC stack:
  Ue4gNode <-> AirProcess <-> EnbNode (inactivity_timeout_s=1.0)
  <-> MmeNode (TCP S1AP, TCP S6a, UDP S11)
  <-> HssNode (TCP S6a)
  <-> SgwNode (UDP S11, UDP S5-C, UDP S1-U, UDP SGi)
  <-> PgwNode (UDP S5-C)

No direct Python handler calls, no manual state manipulation, no synthetic pcap writes.
"""

from __future__ import annotations

import asyncio
import shutil
import socket
import struct
import subprocess
from typing import Any, Dict, List

import pytest

from emu5g.collector.pcapng import PcapNGWriter
from emu5g.epc.enb import EnbNode
from emu5g.epc.hss import HssNode
from emu5g.epc.mme import MmeNode
from emu5g.epc.pgw import PgwNode
from emu5g.epc.sgw import SgwNode
from emu5g.epc.ue import Ue4gNode
from emu5g.radio.air import AirProcess
from emu5g.common.simclock import LocalClock

TSHARK_BIN = shutil.which("tshark") or r"D:\Tools\Wireshark\tshark.exe"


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
    # IPv4 header checksum
    s = 0
    for i in range(0, len(ip_hdr), 2):
        s += (ip_hdr[i] << 8) + ip_hdr[i + 1]
    while s >> 16:
        s = (s & 0xFFFF) + (s >> 16)
    csum = (~s) & 0xFFFF
    ip_hdr = ip_hdr[:10] + struct.pack("!H", csum) + ip_hdr[12:]
    udp_hdr = struct.pack("!HHHH", src_port, dst_port, udp_len, 0)
    return ip_hdr + udp_hdr + payload


def _run_tshark_frames(pcapng_path: str, display_filter: str) -> List[int]:
    """Run tshark with a single display filter and return matching frame numbers."""
    cmd = [
        TSHARK_BIN,
        "-o",
        "nas-eps.null_decipher:FALSE",
        "-r",
        pcapng_path,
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


def test_t7_3a_4g_real_stack_ecm_idle_paging_and_service_request(tmp_path) -> None:
    """E2E real-socket 4G ECM-IDLE -> SGi DL buffer -> S11 DDN -> Paging -> 4-byte Service Request -> DL flush."""
    async def _test() -> str:
        clock = LocalClock()
        pcapng_path = str(tmp_path / "t7_3a_real_stack.pcapng")
        writer = PcapNGWriter(pcapng_path)

        def _on_trace(event: Dict[str, Any]) -> None:
            writer.write_event(event)

        air_proc = None
        pgw = None
        sgw = None
        hss = None
        mme = None
        enb = None
        ue4g = None
        sgi_sock = None

        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.bind(("127.0.0.1", 0))
                air_port = s.getsockname()[1]

            air_proc = AirProcess(
                host="127.0.0.1",
                port=air_port,
                clock=clock,
                config={"rach": {"ra_response_window_ms": 100}},
            )
            air_proc.start()

            # 1. Start PGW on real UDP S5-C
            pgw = PgwNode(
                ip="127.0.0.23",
                s5c_port=0,
                s5u_port=0,
                gx_port=0,
                pgw_id=1,
                trace_callback=_on_trace,
                local_clock=clock,
            )
            await pgw.start()

            # 2. Start HSS on real TCP Diameter S6a
            hss = HssNode(
                ip="127.0.0.24",
                s6a_port=0,
                hss_id=1,
                trace_callback=_on_trace,
                local_clock=clock,
            )
            await hss.start()

            imsi = "001010000000001"
            k = bytes.fromhex("00112233445566778899aabbccddeeff")
            opc = bytes.fromhex("000102030405060708090a0b0c0d0e0f")
            hss.register_subscriber(imsi=imsi, k=k, opc=opc, sqn=32)

            # 3. Start SGW on real UDP S11/S1-U/SGi
            sgw = SgwNode(
                ip="127.0.0.22",
                s11_port=0,
                s1u_port=0,
                sgi_port=0,
                sgw_id=1,
                pgw_ip=pgw.ip,
                pgw_s5c_port=pgw.s5c_port,
                trace_callback=_on_trace,
                local_clock=clock,
            )
            await sgw.start()

            # 4. Start MME on real TCP S1AP + UDP S11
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

            # 5. Start eNB with 1.0s inactivity timer on virtual clock
            enb = EnbNode(
                ip="127.0.0.20",
                s1ap_port=0,
                s1u_port=0,
                x2ap_port=0,
                uu_port=0,
                enb_id=1,
                cell_id=1,
                tac=1,
                mme_ip=mme.ip,
                mme_s1ap_port=mme.s1ap_port,
                trace_callback=_on_trace,
                local_clock=clock,
                inactivity_timeout_s=1.0,
            )
            await enb.start()
            sgw.enb_s1u_port = enb.s1u_port
            enb.setup_air(air_port=air_port, local_clock=clock)
            await enb.connect_mme()

            # 6. Start 4G UE on AirProcess and attach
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
            ue4g.connect_air()
            await asyncio.sleep(0.15)

            await ue4g.start_attach()

            for _ in range(150):
                mme_ctx = mme.ue_contexts.get(1, {})
                sgw_sess = next(iter(sgw.sessions.values()), None)
                if (
                    ue4g.state == "ATTACHED"
                    and ue4g.allocated_ip == "10.45.0.2"
                    and mme_ctx.get("state") == "ATTACHED"
                    and mme_ctx.get("modify_bearer_done")
                    and sgw_sess is not None
                    and sgw_sess.get("enb_s1u_teid") is not None
                ):
                    break
                await asyncio.sleep(0.02)
                clock.advance_by(10)

            assert ue4g.state == "ATTACHED", f"UE failed to attach: state={ue4g.state}"
            assert ue4g.allocated_ip == "10.45.0.2"
            assert ue4g.m_tmsi is not None

            # Phase 1: Advance virtual clock past 1.0s inactivity timer -> ECM-IDLE
            for _ in range(80):
                mme_ctx = mme.ue_contexts.get(1, {})
                sgw_sess = next(iter(sgw.sessions.values()), None)
                if (
                    ue4g.rrc_state == "RRC_IDLE"
                    and ue4g.ecm_state == "ECM-IDLE"
                    and mme_ctx.get("ecm_state") == "ECM-IDLE"
                    and sgw_sess is not None
                    and sgw_sess.get("state") == "IDLE"
                ):
                    break
                clock.advance_by(25)
                await asyncio.sleep(0.02)

            mme_ctx = mme.ue_contexts[1]
            sgw_sess = next(iter(sgw.sessions.values()))
            assert ue4g.rrc_state == "RRC_IDLE", f"Expected RRC_IDLE, got {ue4g.rrc_state}"
            assert ue4g.ecm_state == "ECM-IDLE", f"Expected ECM-IDLE, got {ue4g.ecm_state}"
            assert mme_ctx.get("ecm_state") == "ECM-IDLE"
            assert sgw_sess.get("state") == "IDLE"

            # Phase 2: Send real IPv4/UDP downlink packet over real UDP socket to SGW SGi
            dl_payload = b"epc-dl-paging-data"
            dl_ipv4 = _build_ipv4_udp_packet(
                src_ip="8.8.8.8",
                dst_ip=ue4g.allocated_ip,
                src_port=5300,
                dst_port=5301,
                payload=dl_payload,
            )
            sgi_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sgi_sock.sendto(dl_ipv4, (sgw.ip, sgw.sgi_port))

            # Advance virtual clock gently so RACH RAR window is respected and DDN -> Paging -> Service Request -> DL flush completes
            for _ in range(150):
                if (
                    ue4g.rrc_state == "RRC_CONNECTED"
                    and ue4g.ecm_state == "ECM-CONNECTED"
                    and mme_ctx.get("ecm_state") == "ECM-CONNECTED"
                    and mme_ctx.get("service_request_verified")
                    and sgw_sess.get("state") == "ACTIVE"
                    and len(ue4g.received_dl_packets) >= 1
                ):
                    break
                await asyncio.sleep(0.02)
                if not air_proc.has_messages_in_flight():
                    clock.advance_by(5)

            assert ue4g.rrc_state == "RRC_CONNECTED", f"Expected RRC_CONNECTED, got {ue4g.rrc_state}"
            assert ue4g.ecm_state == "ECM-CONNECTED", f"Expected ECM-CONNECTED, got {ue4g.ecm_state}"
            assert mme_ctx.get("ecm_state") == "ECM-CONNECTED"
            assert mme_ctx.get("service_request_verified") is True
            assert sgw_sess.get("state") == "ACTIVE"
            assert len(ue4g.received_dl_packets) >= 1, "UE did not receive buffered DL packet after Service Request"
            assert dl_payload in ue4g.received_dl_packets[0], (
                f"Expected payload {dl_payload!r} in received DL packet {ue4g.received_dl_packets[0]!r}"
            )

            await asyncio.sleep(0.05)
            return pcapng_path
        finally:
            if sgi_sock:
                sgi_sock.close()
            if ue4g:
                ue4g.stop()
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
            if air_proc:
                air_proc.stop()
            clock.close()
            writer.close()

    pcapng_path = asyncio.run(_test())

    # Unconditional tshark verification: 0 malformed, independent filters (NO ||), strict frame order
    malformed = _run_tshark_frames(pcapng_path, "_ws.malformed")
    assert malformed == [], f"Malformed frames detected by tshark: {malformed}"

    f_ue_ctx_rel_req = _run_tshark_frames(pcapng_path, "s1ap.procedureCode == 18")
    f_rel_ab_req = _run_tshark_frames(pcapng_path, "gtpv2.message_type == 170")
    f_rel_ab_resp = _run_tshark_frames(pcapng_path, "gtpv2.message_type == 171")
    f_ue_ctx_rel_cmd = _run_tshark_frames(pcapng_path, "s1ap.procedureCode == 23")
    f_rrc_rel = _run_tshark_frames(pcapng_path, "lte-rrc.rrcConnectionRelease_element")
    f_ddn = _run_tshark_frames(pcapng_path, "gtpv2.message_type == 176")
    f_ddn_ack = _run_tshark_frames(pcapng_path, "gtpv2.message_type == 177")
    f_s1ap_paging = _run_tshark_frames(pcapng_path, "s1ap.procedureCode == 10")
    f_rrc_paging = _run_tshark_frames(pcapng_path, "lte-rrc.paging_element")
    f_service_req = _run_tshark_frames(
        pcapng_path, "s1ap.procedureCode == 12 && nas_eps.security_header_type == 12"
    )
    f_mb_req = _run_tshark_frames(pcapng_path, "gtpv2.message_type == 34")
    f_gtpu_dl = _run_tshark_frames(pcapng_path, "gtp.message == 255")

    assert f_ue_ctx_rel_req, "Missing S1AP UEContextReleaseRequest (proc 18)"
    assert f_rel_ab_req, "Missing GTPv2-C Release Access Bearers Request (type 170)"
    assert f_rel_ab_resp, "Missing GTPv2-C Release Access Bearers Response (type 171)"
    assert f_ue_ctx_rel_cmd, "Missing S1AP UEContextReleaseCommand (proc 23)"
    assert f_rrc_rel, "Missing LTE RRC RRCConnectionRelease"
    assert f_ddn, "Missing GTPv2-C Downlink Data Notification (type 176)"
    assert f_ddn_ack, "Missing GTPv2-C Downlink Data Notification Ack (type 177)"
    assert f_s1ap_paging, "Missing S1AP Paging (proc 10)"
    assert f_rrc_paging, "Missing LTE RRC Paging on PCCH"
    assert f_service_req, "Missing 4-byte EPS NAS Service Request inside S1AP InitialUEMessage"
    assert len(f_mb_req) >= 2, f"Expected Modify Bearer Request for both Attach and Service Request, got {f_mb_req}"
    assert f_gtpu_dl, "Missing GTPv1-U G-PDU carrying flushed DL data"

    assert f_ue_ctx_rel_req[0] < f_rel_ab_req[0] < f_rel_ab_resp[0] < f_ue_ctx_rel_cmd[0]
    assert f_ue_ctx_rel_cmd[0] < f_rrc_rel[0] < f_ddn[0] < f_ddn_ack[0]
    assert f_ddn_ack[0] < f_s1ap_paging[0] < f_rrc_paging[0] < f_service_req[0]
    assert f_service_req[0] < f_mb_req[-1] < f_gtpu_dl[0]
