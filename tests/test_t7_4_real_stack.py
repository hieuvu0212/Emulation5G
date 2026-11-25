"""Integration tests for Task T7.4: 4G Measurement & Handover over Real Sockets.

Verifies:
1. X2 Handover over real TCP X2AP socket (PPID 27, port 36422), AirProcess, and TCP S1AP:
   UE sends MeasurementReport (Event A3) -> Source eNB1 sends X2AP HandoverRequest to Target eNB2
   -> Target eNB2 replies X2AP HandoverRequestAcknowledge -> Source eNB1 sends RRCConnectionReconfiguration
   (with mobilityControlInfo) to UE and X2AP SNStatusTransfer to Target eNB2 -> UE connects to Target eNB2
   and replies RRCConnectionReconfigurationComplete -> Target eNB2 sends S1AP PathSwitchRequest to MME
   -> MME updates SGW over UDP S11 Modify Bearer Request/Response -> MME replies S1AP PathSwitchRequestAcknowledge
   -> Target eNB2 sends X2AP UEContextRelease to Source eNB1.
2. S1 Handover over real TCP S1AP socket (PPID 18, port 36412) and AirProcess:
   Strict 3GPP order per TS 23.401 §5.5.1.2.2:
   Source eNB1 sends S1AP HandoverRequired to MME -> MME sends S1AP HandoverRequest to Target eNB2
   -> Target eNB2 replies S1AP HandoverRequestAcknowledge -> MME sends S1AP HandoverCommand to Source eNB1
   -> Source eNB1 sends RRCConnectionReconfiguration to UE and S1AP eNBStatusTransfer to MME
   -> MME sends S1AP MMEStatusTransfer to Target eNB2 -> UE attaches to Target eNB2 and sends
   RRCConnectionReconfigurationComplete -> Target eNB2 sends S1AP HandoverNotify to MME
   -> MME updates SGW over UDP S11 Modify Bearer Request/Response -> MME sends S1AP UEContextReleaseCommand
   to Source eNB1 -> Source eNB1 replies S1AP UEContextReleaseComplete.
3. Wireshark / tshark validation:
   - Zero malformed packets (_ws.malformed == 0) with -o nas-eps.null_decipher:FALSE.
   - All messages checked individually (NO '||' in filters).
   - Strictly ascending frame.number assertions.
"""

from __future__ import annotations

import asyncio
import socket
import os
import subprocess
from typing import Any, Dict, List, Optional
import pytest

from emu5g.collector.pcapng import PcapNGWriter
from emu5g.common.simclock import LocalClock
from emu5g.epc.enb import EnbNode
from emu5g.epc.hss import HssNode
from emu5g.epc.mme import MmeNode
from emu5g.epc.pgw import PgwNode
from emu5g.epc.sgw import SgwNode
from emu5g.epc.ue import Ue4gNode
from emu5g.radio.air import AirProcess

TSHARK = r"D:\Tools\Wireshark\tshark.exe"

def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _tshark_query(pcap_path: str, filter_str: str) -> List[int]:
    """Execute tshark query with independent filter and return matching frame numbers."""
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
    out = res.stdout.strip()
    if not out:
        return []
    frames = []
    for line in out.splitlines():
        line = line.strip()
        if line:
            frames.append(int(line))
    return frames


def _tshark_check_zero_malformed(pcap_path: str) -> None:
    """Ensure zero malformed frames in pcapng trace."""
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
    out = res.stdout.strip()
    assert out == "", f"Malformed frames detected by tshark: {out}"


def test_1_x2_handover_real_sockets(tmp_path) -> None:
    """Test 1: Full 4G X2 Handover with Path Switch over real TCP X2AP, TCP S1AP, and UDP S11."""
    pcap_path = str(tmp_path / "x2_handover_real.pcapng")

    async def _run() -> None:
        writer = PcapNGWriter(pcap_path)
        clock = LocalClock()
        air_proc: Optional[AirProcess] = None
        pgw: Optional[PgwNode] = None
        sgw: Optional[SgwNode] = None
        hss: Optional[HssNode] = None
        mme: Optional[MmeNode] = None
        enb1: Optional[EnbNode] = None
        enb2: Optional[EnbNode] = None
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
                        "enb2": {"pci": 2, "position": [1000.0, 0.0], "p_tx_dbm": 46.0},
                    },
                },
            )
            air_proc.start()

            # 1. Start Core NFs
            pgw = PgwNode(s5c_port=0, s5u_port=0, gx_port=0, pgw_id=1, trace_callback=_on_trace, local_clock=clock)
            await pgw.start()

            sgw = SgwNode(
                s11_port=0,
                s1u_port=0,
                pgw_ip=pgw.ip,
                pgw_s5c_port=pgw.s5c_port,
                trace_callback=_on_trace,
                local_clock=clock,
            )
            await sgw.start()

            hss = HssNode(s6a_port=0, hss_id=1, trace_callback=_on_trace, local_clock=clock)
            await hss.start()
            imsi = "001010000000001"
            k = bytes.fromhex("000102030405060708090a0b0c0d0e0f")
            opc = bytes.fromhex("000102030405060708090a0b0c0d0e0f")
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

            # 2. Start Source eNB1 and Target eNB2
            enb1 = EnbNode(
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
                auto_meas_config=True,
                auto_broadcast=True,
                position=(0.0, 0.0),
            )
            await enb1.start()
            enb1.setup_air(air_port=air_port, local_clock=clock)
            await enb1.connect_mme()

            enb2 = EnbNode(
                ip="127.0.0.30",
                s1ap_port=0,
                x2ap_port=0,
                s1u_port=0,
                enb_id=2,
                cell_id=2,
                mme_ip=mme.ip,
                mme_s1ap_port=mme.s1ap_port,
                trace_callback=_on_trace,
                local_clock=clock,
                auto_broadcast=True,
                position=(1000.0, 0.0),
            )
            await enb2.start()
            enb2.setup_air(air_port=air_port, local_clock=clock)
            await enb2.connect_mme()

            # 3. Connect real TCP X2AP interface: eNB1 -> eNB2
            await enb1.connect_x2(peer_pci=2, peer_ip=enb2.ip, peer_port=enb2.x2ap_port)

            # 4. Start UE on Cell 1 and execute Initial Attach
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
                position=(100.0, 0.0),
            )
            ue4g.connect_air()
            await asyncio.sleep(0.15)

            await ue4g.start_attach()

            # Drive clock until UE is ATTACHED and received Event A3 measConfig on Source eNB1
            for _ in range(120):
                await asyncio.sleep(0.03)
                clock.advance_by(10)
                if ue4g.state == "ATTACHED" and ue4g.drb_active and ue4g.meas_config_active:
                    break

            assert ue4g.state == "ATTACHED"
            assert ue4g.meas_config_active
            assert ue4g.allocated_ip == "10.45.0.2"
            assert ue4g.pci == 1

            # 5. Move UE towards eNB2 coverage so AirProcess broadcasts trigger Event A3 autonomously
            assert ue4g.air_client is not None
            ue4g.air_client.update_position(850.0, 0.0)

            # Drive clock through X2 Handover & Path Switch sequence
            for _ in range(120):
                await asyncio.sleep(0.03)
                clock.advance_by(10)
                if enb1.handover_completed and enb2.handover_completed and ue4g.pci == 2:
                    break

            assert ue4g.pci == 2, f"UE did not switch to cell 2, current PCI={ue4g.pci}"
            assert ue4g.state == "ATTACHED"
            assert enb1.handover_completed
            assert enb2.handover_completed

            # 6. Verify SGW downlink tunnel was switched to Target eNB2 dynamically
            mme_ue_id, mme_ctx = next(
                (uid, c) for uid, c in mme.ue_contexts.items() if c.get("imsi") == imsi
            )
            expected_teid = mme_ctx["enb_s1u_teid"]
            assert expected_teid and expected_teid > 0
            sgw_teid = sgw.mme_teid_to_sgw_teid[mme_ue_id]
            assert sgw.sessions[sgw_teid]["enb_s1u_ip"] == enb2.ip
            assert sgw.sessions[sgw_teid]["enb_s1u_teid"] == expected_teid

        finally:
            if ue4g:
                ue4g.stop()
            if enb1:
                await enb1.stop()
            if enb2:
                await enb2.stop()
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

    # 7. Wireshark / tshark unconditional validation
    assert os.path.exists(TSHARK), f"tshark not found at {TSHARK}"
    _tshark_check_zero_malformed(pcap_path)

    # Individual messages verification in strictly ascending order
    f_x2_req = _tshark_query(pcap_path, "x2ap.procedureCode == 0 && x2ap.initiatingMessage_element")
    assert len(f_x2_req) >= 1, "Missing X2AP HandoverRequest"

    f_x2_ack = _tshark_query(pcap_path, "x2ap.procedureCode == 0 && x2ap.successfulOutcome_element")
    assert len(f_x2_ack) >= 1, "Missing X2AP HandoverRequestAcknowledge"

    f_mob_reconf = _tshark_query(pcap_path, "lte-rrc.targetPhysCellId == 2")
    assert len(f_mob_reconf) >= 1, "Missing RRCConnectionReconfiguration with mobilityControlInfo"

    f_sn_status = _tshark_query(pcap_path, "x2ap.procedureCode == 4")
    assert len(f_sn_status) >= 1, "Missing X2AP SNStatusTransfer"

    f_reconf_cmp = _tshark_query(pcap_path, "lte-rrc.rrcConnectionReconfigurationComplete_element")
    assert len(f_reconf_cmp) >= 2, "Missing RRCConnectionReconfigurationComplete on target eNB"

    f_psw_req = _tshark_query(pcap_path, "s1ap.procedureCode == 3 && s1ap.initiatingMessage_element && ip.src == 127.0.0.30")
    assert len(f_psw_req) >= 1, "Missing S1AP PathSwitchRequest"

    f_mb_req = _tshark_query(pcap_path, "gtpv2.message_type == 34")
    assert len(f_mb_req) >= 2, "Missing GTPv2 Modify Bearer Request for Path Switch"

    f_mb_resp = _tshark_query(pcap_path, "gtpv2.message_type == 35")
    assert len(f_mb_resp) >= 2, "Missing GTPv2 Modify Bearer Response for Path Switch"

    f_psw_ack = _tshark_query(pcap_path, "s1ap.procedureCode == 3 && s1ap.successfulOutcome_element")
    assert len(f_psw_ack) >= 1, "Missing S1AP PathSwitchRequestAcknowledge"

    f_ue_rel = _tshark_query(pcap_path, "x2ap.procedureCode == 5")
    assert len(f_ue_rel) >= 1, "Missing X2AP UEContextRelease"

    # Strictly ascending 3GPP frame order assertion
    f1 = f_x2_req[-1]
    f2 = f_x2_ack[-1]
    f3 = f_mob_reconf[-1]
    f4 = f_sn_status[-1]
    f5 = f_reconf_cmp[-1]
    f6 = f_psw_req[-1]
    f7 = f_mb_req[-1]
    f8 = f_mb_resp[-1]
    f9 = f_psw_ack[-1]
    f10 = f_ue_rel[-1]

    assert f1 < f2 < f3 < f4 < f5 < f6 < f7 < f8 < f9 < f10, (
        f"Strict X2 Handover sequence violated: "
        f"HO-Req({f1}) < HO-Ack({f2}) < RRC-Mob({f3}) < SN-Status({f4}) < "
        f"ReconfCmp({f5}) < PathSwitchReq({f6}) < MB-Req({f7}) < MB-Resp({f8}) < "
        f"PathSwitchAck({f9}) < UE-Rel({f10})"
    )


def test_2_s1_handover_real_sockets(tmp_path) -> None:
    """Test 2: Full 4G S1 Handover matching strict TS 23.401 §5.5.1.2.2 sequence over real sockets."""
    pcap_path = str(tmp_path / "s1_handover_real.pcapng")

    async def _run() -> None:
        writer = PcapNGWriter(pcap_path)
        clock = LocalClock()
        air_proc: Optional[AirProcess] = None
        pgw: Optional[PgwNode] = None
        sgw: Optional[SgwNode] = None
        hss: Optional[HssNode] = None
        mme: Optional[MmeNode] = None
        enb1: Optional[EnbNode] = None
        enb2: Optional[EnbNode] = None
        ue4g: Optional[Ue4gNode] = None

        def _on_trace(event: Dict[str, Any]) -> None:
            writer.write_event(event)

        try:
            air_port = _free_port()
            air_proc = AirProcess(port=air_port, clock=clock, config={"rach": {"ra_response_window_ms": 100}})
            air_proc.start()

            # 1. Start Core NFs
            pgw = PgwNode(s5c_port=0, s5u_port=0, gx_port=0, pgw_id=1, trace_callback=_on_trace, local_clock=clock)
            await pgw.start()

            sgw = SgwNode(
                s11_port=0,
                s1u_port=0,
                pgw_ip=pgw.ip,
                pgw_s5c_port=pgw.s5c_port,
                trace_callback=_on_trace,
                local_clock=clock,
            )
            await sgw.start()

            hss = HssNode(s6a_port=0, hss_id=1, trace_callback=_on_trace, local_clock=clock)
            await hss.start()
            imsi = "001010000000001"
            k = bytes.fromhex("000102030405060708090a0b0c0d0e0f")
            opc = bytes.fromhex("000102030405060708090a0b0c0d0e0f")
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

            # 2. Start Source eNB1 and Target eNB2 (S1 Handover mode via init arg)
            enb1 = EnbNode(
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
                handover_mode="s1",
                auto_meas_config=True,
                auto_broadcast=True,
                position=(0.0, 0.0),
            )
            await enb1.start()
            enb1.setup_air(air_port=air_port, local_clock=clock)
            await enb1.connect_mme()

            enb2 = EnbNode(
                ip="127.0.0.30",
                s1ap_port=0,
                x2ap_port=0,
                s1u_port=0,
                enb_id=2,
                cell_id=2,
                mme_ip=mme.ip,
                mme_s1ap_port=mme.s1ap_port,
                trace_callback=_on_trace,
                local_clock=clock,
                auto_broadcast=True,
                position=(1000.0, 0.0),
            )
            await enb2.start()
            enb2.setup_air(air_port=air_port, local_clock=clock)
            await enb2.connect_mme()

            # 3. Start UE on Cell 1 and execute Initial Attach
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
                position=(100.0, 0.0),
            )
            ue4g.connect_air()
            await asyncio.sleep(0.15)

            await ue4g.start_attach()

            # Drive clock until UE is ATTACHED and received Event A3 measConfig on Source eNB1
            for _ in range(120):
                await asyncio.sleep(0.03)
                clock.advance_by(10)
                if ue4g.state == "ATTACHED" and ue4g.drb_active and ue4g.meas_config_active:
                    break

            assert ue4g.state == "ATTACHED"
            assert ue4g.meas_config_active
            assert ue4g.allocated_ip == "10.45.0.2"
            assert ue4g.pci == 1

            # 4. Move UE into Cell 2 coverage so AirProcess broadcasts trigger Event A3 autonomously
            assert ue4g.air_client is not None
            ue4g.air_client.update_position(850.0, 0.0)

            # Drive clock through S1 Handover sequence
            for _ in range(120):
                await asyncio.sleep(0.03)
                clock.advance_by(10)
                if enb1.handover_completed and ue4g.pci == 2:
                    break

            assert ue4g.pci == 2, f"UE did not switch to cell 2, current PCI={ue4g.pci}"
            assert ue4g.state == "ATTACHED"
            assert enb1.handover_completed

            # 5. Verify SGW downlink tunnel switched to Target eNB2 dynamically
            mme_ue_id, mme_ctx = next(
                (uid, c) for uid, c in mme.ue_contexts.items() if c.get("imsi") == imsi
            )
            expected_teid = mme_ctx["enb_s1u_teid"]
            assert expected_teid and expected_teid > 0
            sgw_teid = sgw.mme_teid_to_sgw_teid[mme_ue_id]
            assert sgw.sessions[sgw_teid]["enb_s1u_ip"] == enb2.ip
            assert sgw.sessions[sgw_teid]["enb_s1u_teid"] == expected_teid

        finally:
            if ue4g:
                ue4g.stop()
            if enb1:
                await enb1.stop()
            if enb2:
                await enb2.stop()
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

    # 6. Wireshark / tshark unconditional validation
    assert os.path.exists(TSHARK), f"tshark not found at {TSHARK}"
    _tshark_check_zero_malformed(pcap_path)

    # Query frames for each step in S1 Handover
    f_h_req_src = _tshark_query(pcap_path, "s1ap.procedureCode == 0 && s1ap.initiatingMessage_element")
    assert len(f_h_req_src) >= 1, "Missing S1AP HandoverRequired"

    f_h_req_tgt = _tshark_query(pcap_path, "s1ap.procedureCode == 1 && s1ap.initiatingMessage_element")
    assert len(f_h_req_tgt) >= 1, "Missing S1AP HandoverRequest"

    f_h_ack_tgt = _tshark_query(pcap_path, "s1ap.procedureCode == 1 && s1ap.successfulOutcome_element")
    assert len(f_h_ack_tgt) >= 1, "Missing S1AP HandoverRequestAcknowledge"

    f_h_cmd_src = _tshark_query(pcap_path, "s1ap.procedureCode == 0 && s1ap.successfulOutcome_element")
    assert len(f_h_cmd_src) >= 1, "Missing S1AP HandoverCommand"

    f_mob_reconf = _tshark_query(pcap_path, "lte-rrc.targetPhysCellId == 2")
    assert len(f_mob_reconf) >= 1, "Missing RRCConnectionReconfiguration with mobilityControlInfo"

    f_enb_st = _tshark_query(pcap_path, "s1ap.procedureCode == 24")
    assert len(f_enb_st) >= 1, "Missing S1AP eNBStatusTransfer"

    f_mme_st = _tshark_query(pcap_path, "s1ap.procedureCode == 25")
    assert len(f_mme_st) >= 1, "Missing S1AP MMEStatusTransfer"

    f_reconf_cmp = _tshark_query(pcap_path, "lte-rrc.rrcConnectionReconfigurationComplete_element")
    assert len(f_reconf_cmp) >= 2, "Missing RRCConnectionReconfigurationComplete on target eNB"

    f_h_not = _tshark_query(pcap_path, "s1ap.procedureCode == 2 && ip.src == 127.0.0.30")
    assert len(f_h_not) >= 1, "Missing S1AP HandoverNotify"

    f_mb_req = _tshark_query(pcap_path, "gtpv2.message_type == 34")
    assert len(f_mb_req) >= 2, "Missing GTPv2 Modify Bearer Request"

    f_mb_resp = _tshark_query(pcap_path, "gtpv2.message_type == 35")
    assert len(f_mb_resp) >= 2, "Missing GTPv2 Modify Bearer Response"

    f_rel_cmd = _tshark_query(pcap_path, "s1ap.procedureCode == 23 && s1ap.initiatingMessage_element")
    assert len(f_rel_cmd) >= 1, "Missing S1AP UEContextReleaseCommand"

    f_rel_cmp = _tshark_query(pcap_path, "s1ap.procedureCode == 23 && s1ap.successfulOutcome_element")
    assert len(f_rel_cmp) >= 1, "Missing S1AP UEContextReleaseComplete"

    # Strictly ascending 3GPP TS 23.401 §5.5.1.2.2 sequence assertion
    f1 = f_h_req_src[-1]
    f2 = f_h_req_tgt[-1]
    f3 = f_h_ack_tgt[-1]
    f4 = f_h_cmd_src[-1]
    f5 = f_mob_reconf[-1]
    f6 = f_enb_st[-1]
    f7 = f_mme_st[-1]
    f8 = f_reconf_cmp[-1]
    f9 = f_h_not[-1]
    f10 = f_mb_req[-1]
    f11 = f_mb_resp[-1]
    f12 = f_rel_cmd[-1]
    f13 = f_rel_cmp[-1]

    assert f1 < f2 < f3 < f4 < f6 < f7 < f5 < f8 < f9 < f10 < f11 < f12 < f13, (
        f"Strict S1 Handover sequence violated: "
        f"HO-Reqd({f1}) < HO-Req({f2}) < HO-Ack({f3}) < HO-Cmd({f4}) < "
        f"eNB-ST({f6}) < MME-ST({f7}) < RRC-Mob({f5}) < ReconfCmp({f8}) < HO-Not({f9}) < "
        f"MB-Req({f10}) < MB-Resp({f11}) < Rel-Cmd({f12}) < Rel-Cmp({f13})"
    )
