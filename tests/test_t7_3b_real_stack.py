"""Task T7.3b: Real-Socket 4G Inter-MME TAU (UDP S10) & MO/MT Detach E2E Tests.

Covers:
1. Inter-MME TAU over real UDP S10 (Context Request 130 -> Context Response 131
   carrying real K_ASME/NAS counts -> Context Acknowledge 132 -> S11 Modify Bearer ->
   TAU Accept 0x49 -> TAU Complete 0x4a).
2. UE MO Normal Detach (0x45 -> S11 Delete Session 36/37 -> 0x46).
3. UE MO Switch-off Detach (0x45 with switch_off=1 -> S11 Delete Session 36/37, NO 0x46).
4. Network MT Detach (0x45 -> UE replies 0x46 -> S11 Delete Session 36/37).

No direct Python handler calls, no manual state manipulation, no synthetic pcap writes.
"""

from __future__ import annotations

import asyncio
import shutil
import socket
import subprocess
from typing import Any, Dict, List, Tuple

from emu5g.collector.pcapng import PcapNGWriter
from emu5g.common.simclock import LocalClock
from emu5g.epc.enb import EnbNode
from emu5g.epc.hss import HssNode
from emu5g.epc.mme import MmeNode
from emu5g.epc.pgw import PgwNode
from emu5g.epc.sgw import SgwNode
from emu5g.epc.ue import Ue4gNode
from emu5g.radio.air import AirProcess

TSHARK_BIN = shutil.which("tshark") or r"D:\Tools\Wireshark\tshark.exe"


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


async def _wait_for_attach(
    ue4g: Ue4gNode,
    mme: MmeNode,
    sgw: SgwNode,
    clock: LocalClock,
    max_iters: int = 150,
) -> None:
    """Advance virtual clock until UE, MME, and SGW complete Initial Attach."""
    for _ in range(max_iters):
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
            return
        await asyncio.sleep(0.02)
        clock.advance_by(10)


def test_t7_3b_real_stack_inter_mme_tau_s10_udp(tmp_path) -> None:
    """E2E real-socket Inter-MME TAU over UDP S10 (old_mme TAC=1 -> new_mme TAC=2)."""
    async def _test() -> str:
        clock = LocalClock()
        pcapng_path = str(tmp_path / "t7_3b_inter_mme_tau.pcapng")
        writer = PcapNGWriter(pcapng_path)

        def _on_trace(event: Dict[str, Any]) -> None:
            writer.write_event(event)

        air_proc = None
        pgw = None
        sgw = None
        hss = None
        old_mme = None
        new_mme = None
        enb1 = None
        enb2 = None
        ue4g = None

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

            # Old MME (TAC=1, MMEC=1, real UDP S10)
            old_mme = MmeNode(
                ip="127.0.0.21",
                s1ap_port=0,
                s11_port=0,
                s6a_port=0,
                s10_port=0,
                mme_id=1,
                mme_code=1,
                tac=1,
                hss_ip=hss.ip,
                hss_s6a_port=hss.s6a_port,
                sgw_ip=sgw.ip,
                sgw_s11_port=sgw.s11_port,
                enable_full_attach=True,
                trace_callback=_on_trace,
                local_clock=clock,
            )
            await old_mme.start()

            # New MME (TAC=2, MMEC=2, real UDP S10 pointing to Old MME)
            new_mme = MmeNode(
                ip="127.0.0.27",
                s1ap_port=0,
                s11_port=0,
                s6a_port=0,
                s10_port=0,
                mme_id=2,
                mme_code=2,
                tac=2,
                hss_ip=hss.ip,
                hss_s6a_port=hss.s6a_port,
                sgw_ip=sgw.ip,
                sgw_s11_port=sgw.s11_port,
                peer_mme_ip=old_mme.ip,
                peer_mme_s10_port=old_mme.s10_port,
                enable_full_attach=True,
                trace_callback=_on_trace,
                local_clock=clock,
            )
            await new_mme.start()

            # eNB1 (TAC=1, PCI=1 -> Old MME)
            enb1 = EnbNode(
                ip="127.0.0.20",
                s1ap_port=0,
                s1u_port=0,
                x2ap_port=0,
                uu_port=0,
                enb_id=1,
                cell_id=1,
                tac=1,
                mme_ip=old_mme.ip,
                mme_s1ap_port=old_mme.s1ap_port,
                trace_callback=_on_trace,
                local_clock=clock,
            )
            await enb1.start()
            enb1.setup_air(air_port=air_port, local_clock=clock)
            await enb1.connect_mme()

            # eNB2 (TAC=2, PCI=2 -> New MME)
            enb2 = EnbNode(
                ip="127.0.0.26",
                s1ap_port=0,
                s1u_port=0,
                x2ap_port=0,
                uu_port=0,
                enb_id=2,
                cell_id=2,
                tac=2,
                mme_ip=new_mme.ip,
                mme_s1ap_port=new_mme.s1ap_port,
                trace_callback=_on_trace,
                local_clock=clock,
            )
            await enb2.start()
            enb2.setup_air(air_port=air_port, local_clock=clock)
            await enb2.connect_mme()

            # Attach UE on eNB1 / Old MME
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
            await _wait_for_attach(ue4g, old_mme, sgw, clock)
            assert ue4g.state == "ATTACHED"
            assert ue4g.allocated_ip == "10.45.0.2"

            # Move UE to eNB2 (PCI=2, TAC=2) and broadcast SIB1 (TAC=2) over AirProcess
            ue4g.move_to_cell(2)
            await asyncio.sleep(0.05)
            enb2.broadcast_sib1()

            for _ in range(150):
                new_ctx = new_mme.ue_contexts.get(1, {})
                old_ctx = old_mme.ue_contexts.get(1, {})
                if (
                    ue4g.tau_completed
                    and ue4g.current_tac == 2
                    and new_ctx.get("s10_context_transferred")
                    and new_ctx.get("tau_complete_received")
                    and old_ctx.get("s10_context_ack_received")
                ):
                    break
                await asyncio.sleep(0.02)
                if not air_proc.has_messages_in_flight():
                    clock.advance_by(5)

            new_ctx = new_mme.ue_contexts[1]
            old_ctx = old_mme.ue_contexts[1]
            sgw_sess = next(iter(sgw.sessions.values()))

            assert ue4g.tau_completed is True, f"TAU did not complete: state={ue4g.state}, err={ue4g.last_error}"
            assert ue4g.current_tac == 2
            assert 2 in ue4g.registered_tacs
            assert new_ctx.get("s10_context_transferred") is True
            assert new_ctx.get("tau_complete_received") is True
            assert new_ctx.get("kasme") == old_ctx.get("kasme")
            assert old_ctx.get("s10_context_ack_received") is True
            assert sgw_sess.get("mme_s11_ip") == new_mme.ip

            await asyncio.sleep(0.05)
            return pcapng_path
        finally:
            if ue4g:
                ue4g.stop()
            if enb2:
                await enb2.stop()
            if enb1:
                await enb1.stop()
            if new_mme:
                await new_mme.stop()
            if old_mme:
                await old_mme.stop()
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

    malformed = _run_tshark_frames(pcapng_path, "_ws.malformed")
    assert malformed == [], f"Malformed frames detected by tshark: {malformed}"

    f_tau_req = _run_tshark_frames(pcapng_path, "nas_eps.nas_msg_emm_type == 0x48")
    f_ctx_req = _run_tshark_frames(pcapng_path, "gtpv2.message_type == 130")
    f_ctx_resp = _run_tshark_frames(pcapng_path, "gtpv2.message_type == 131")
    f_ctx_ack = _run_tshark_frames(pcapng_path, "gtpv2.message_type == 132")
    f_tau_acc = _run_tshark_frames(pcapng_path, "nas_eps.nas_msg_emm_type == 0x49")
    f_tau_cmp = _run_tshark_frames(pcapng_path, "nas_eps.nas_msg_emm_type == 0x4a")

    assert f_tau_req, "Missing Tracking Area Update Request (0x48)"
    assert f_ctx_req, "Missing GTPv2-C S10 Context Request (130)"
    assert f_ctx_resp, "Missing GTPv2-C S10 Context Response (131)"
    assert f_ctx_ack, "Missing GTPv2-C S10 Context Acknowledge (132)"
    assert f_tau_acc, "Missing Tracking Area Update Accept (0x49)"
    assert f_tau_cmp, "Missing Tracking Area Update Complete (0x4a)"

    assert f_tau_req[0] < f_ctx_req[0] < f_ctx_resp[0] < f_ctx_ack[0] < f_tau_acc[0] < f_tau_cmp[0]


async def _run_single_mme_detach_scenario(
    pcapng_path: str,
    mode: str,
) -> Tuple[Ue4gNode, MmeNode, SgwNode]:
    """Run a full real-socket Attach + Detach scenario (mode: 'mo_normal' | 'mo_switch_off' | 'mt')."""
    clock = LocalClock()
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
        )
        await enb.start()
        enb.setup_air(air_port=air_port, local_clock=clock)
        await enb.connect_mme()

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
        await _wait_for_attach(ue4g, mme, sgw, clock)
        assert ue4g.state == "ATTACHED"
        assert len(sgw.sessions) == 1

        if mode == "mo_normal":
            await ue4g.start_detach(switch_off=0)
            for _ in range(100):
                if (
                    ue4g.state == "DETACHED"
                    and ue4g.detach_accept_received
                    and mme.ue_contexts[1]["state"] == "DETACHED"
                    and len(sgw.sessions) == 0
                ):
                    break
                await asyncio.sleep(0.02)
                clock.advance_by(10)
        elif mode == "mo_switch_off":
            await ue4g.start_detach(switch_off=1)
            for _ in range(100):
                if (
                    ue4g.state == "DETACHED"
                    and mme.ue_contexts[1]["state"] == "DETACHED"
                    and len(sgw.sessions) == 0
                ):
                    break
                await asyncio.sleep(0.02)
                clock.advance_by(10)
        elif mode == "mt":
            await mme.initiate_network_detach(mme_ue_s1ap_id=1, detach_type=1)
            for _ in range(100):
                if (
                    ue4g.state == "DETACHED"
                    and mme.ue_contexts[1]["state"] == "DETACHED"
                    and mme.ue_contexts[1].get("detach_accept_received")
                    and len(sgw.sessions) == 0
                ):
                    break
                await asyncio.sleep(0.02)
                clock.advance_by(10)

        await asyncio.sleep(0.05)
        return ue4g, mme, sgw
    finally:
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


def test_t7_3b_real_stack_detach_mo_normal(tmp_path) -> None:
    """E2E real-socket UE MO Normal Detach (0x45 -> S11 Delete Session 36/37 -> 0x46)."""
    pcapng_path = str(tmp_path / "t7_3b_detach_mo_normal.pcapng")
    ue4g, mme, sgw = asyncio.run(_run_single_mme_detach_scenario(pcapng_path, "mo_normal"))

    assert ue4g.state == "DETACHED"
    assert ue4g.detach_accept_received is True
    assert mme.ue_contexts[1]["state"] == "DETACHED"
    assert mme.ue_contexts[1]["switch_off_detach"] is False
    assert len(sgw.sessions) == 0

    malformed = _run_tshark_frames(pcapng_path, "_ws.malformed")
    assert malformed == [], f"Malformed frames detected by tshark: {malformed}"

    f_det_req = _run_tshark_frames(pcapng_path, "nas_eps.nas_msg_emm_type == 0x45")
    f_del_req = _run_tshark_frames(pcapng_path, "gtpv2.message_type == 36")
    f_del_resp = _run_tshark_frames(pcapng_path, "gtpv2.message_type == 37")
    f_det_acc = _run_tshark_frames(pcapng_path, "nas_eps.nas_msg_emm_type == 0x46")

    assert f_det_req, "Missing Detach Request (0x45)"
    assert f_del_req, "Missing GTPv2-C Delete Session Request (36)"
    assert f_del_resp, "Missing GTPv2-C Delete Session Response (37)"
    assert f_det_acc, "Missing Detach Accept (0x46)"
    assert f_det_req[0] < f_del_req[0] < f_del_resp[0] < f_det_acc[0]


def test_t7_3b_real_stack_detach_mo_switch_off(tmp_path) -> None:
    """E2E real-socket UE MO Switch-off Detach (0x45 -> S11 Delete Session 36/37, NO 0x46)."""
    pcapng_path = str(tmp_path / "t7_3b_detach_mo_switch_off.pcapng")
    ue4g, mme, sgw = asyncio.run(_run_single_mme_detach_scenario(pcapng_path, "mo_switch_off"))

    assert ue4g.state == "DETACHED"
    assert ue4g.detach_accept_received is False
    assert mme.ue_contexts[1]["state"] == "DETACHED"
    assert mme.ue_contexts[1]["switch_off_detach"] is True
    assert len(sgw.sessions) == 0

    malformed = _run_tshark_frames(pcapng_path, "_ws.malformed")
    assert malformed == [], f"Malformed frames detected by tshark: {malformed}"

    f_det_req = _run_tshark_frames(pcapng_path, "nas_eps.nas_msg_emm_type == 0x45")
    f_del_req = _run_tshark_frames(pcapng_path, "gtpv2.message_type == 36")
    f_del_resp = _run_tshark_frames(pcapng_path, "gtpv2.message_type == 37")
    f_det_acc = _run_tshark_frames(pcapng_path, "nas_eps.nas_msg_emm_type == 0x46")

    assert f_det_req, "Missing Switch-off Detach Request (0x45)"
    assert f_del_req, "Missing GTPv2-C Delete Session Request (36)"
    assert f_del_resp, "Missing GTPv2-C Delete Session Response (37)"
    assert f_det_acc == [], f"Switch-off Detach MUST NOT send Detach Accept (0x46), got {f_det_acc}"
    assert f_det_req[0] < f_del_req[0] < f_del_resp[0]


def test_t7_3b_real_stack_detach_mt_network_initiated(tmp_path) -> None:
    """E2E real-socket Network MT Detach (0x45 -> UE replies 0x46 -> S11 Delete Session 36/37)."""
    pcapng_path = str(tmp_path / "t7_3b_detach_mt.pcapng")
    ue4g, mme, sgw = asyncio.run(_run_single_mme_detach_scenario(pcapng_path, "mt"))

    assert ue4g.state == "DETACHED"
    assert mme.ue_contexts[1]["state"] == "DETACHED"
    assert mme.ue_contexts[1]["detach_accept_received"] is True
    assert len(sgw.sessions) == 0

    malformed = _run_tshark_frames(pcapng_path, "_ws.malformed")
    assert malformed == [], f"Malformed frames detected by tshark: {malformed}"

    f_det_req = _run_tshark_frames(pcapng_path, "nas_eps.nas_msg_emm_type == 0x45")
    f_det_acc = _run_tshark_frames(pcapng_path, "nas_eps.nas_msg_emm_type == 0x46")
    f_del_req = _run_tshark_frames(pcapng_path, "gtpv2.message_type == 36")
    f_del_resp = _run_tshark_frames(pcapng_path, "gtpv2.message_type == 37")

    assert f_det_req, "Missing Network MT Detach Request (0x45)"
    assert f_det_acc, "Missing UE Detach Accept (0x46)"
    assert f_del_req, "Missing GTPv2-C Delete Session Request (36)"
    assert f_del_resp, "Missing GTPv2-C Delete Session Response (37)"
    assert f_det_req[0] < f_det_acc[0] < f_del_req[0] < f_del_resp[0]
