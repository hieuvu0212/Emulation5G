"""Task T7.2b: 4G EPC Initial Attach Complete & Default EPS Bearer over Real Socket Stack.

Verifies over real sockets (no direct Python handler calls, no fabricated pcaps):
1. Real nodes started on loopback sockets: AirProcess, PgwNode (UDP S5-C), SgwNode (UDP S11/S5-C),
   HssNode (TCP S6a), MmeNode (TCP S1AP, UDP S11, TCP S6a), EnbNode (TCP S1AP, AirClient),
   Ue4gNode (AirClient).
2. Calling only `await ue4g.start_attach()` autonomously executes:
   - RACH + RRC Setup + Attach Request (EIT=1) -> S6a AIR/AIA -> Auth Req/Resp -> NAS SMC/Complete
   - NAS ESM Information Request (0xd9) -> ESM Information Response (0xda, APN="internet")
   - Diameter S6a ULR/ULA (Command-Code 316) strictly AFTER ESM Information Response (TS 23.401 §5.3.2.1)
   - GTPv2-C S11/S5-C Create Session Request (32) -> PGW allocates 10.45.0.2 -> Create Session Response (33)
   - S1AP InitialContextSetupRequest (proc 9) carrying Attach Accept (0x42) + Activate Default EPS Bearer (0xc1)
   - LTE RRC SecurityModeCommand/Complete -> UECapabilityEnquiry/Information ->
     RRCConnectionReconfiguration (DRB1 + Attach Accept) -> RRCConnectionReconfigurationComplete
   - S1AP InitialContextSetupResponse (proc 9) + ULInformationTransfer (Attach Complete 0x43 + 0xc2)
   - GTPv2-C S11 Modify Bearer Request (34) -> Modify Bearer Response (35)
3. Unconditional tshark verification with 0 malformed packets and strict ascending frame order (no "||").
"""

from __future__ import annotations

import asyncio
import os
import shutil
import socket
import subprocess
from typing import Any, Dict, List

from emu5g.collector.pcapng import PcapNGWriter
from emu5g.common.simclock import LocalClock
from emu5g.epc.enb import EnbNode
from emu5g.epc.hss import HssNode
from emu5g.epc.mme import MmeNode
from emu5g.epc.pgw import PgwNode
from emu5g.epc.sgw import SgwNode
from emu5g.epc.ue import Ue4gNode
from emu5g.radio.air import AirProcess

TSHARK = os.environ.get("TSHARK") or shutil.which("tshark") or r"D:\Tools\Wireshark\tshark.exe"


def _tshark_frames(pcapng_path: str, display_filter: str) -> List[int]:
    res = subprocess.run(
        [TSHARK, "-n", "-o", "nas-eps.null_decipher:FALSE", "-r", pcapng_path, "-Y", display_filter, "-T", "fields", "-e", "frame.number"],
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, f"tshark failed for '{display_filter}': {res.stderr}"
    return [int(line.strip()) for line in res.stdout.strip().splitlines() if line.strip()]


def test_t7_2b_4g_real_stack_attach_complete_and_default_bearer(tmp_path) -> None:
    """E2E real-socket 4G Initial Attach Complete & Default EPS Bearer (EBI=5, IP=10.45.0.2)."""
    async def _test() -> str:
        clock = LocalClock()
        pcapng_path = str(tmp_path / "t7_2b_real_stack.pcapng")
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

            # 1. Start PGW on real UDP S5-C/S5-U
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

            # 2. Start SGW on real UDP S11/S1-U pointing to PGW over UDP S5-C
            sgw = SgwNode(
                ip="127.0.0.22",
                s11_port=0,
                s1u_port=0,
                sgw_id=1,
                pgw_ip=pgw.ip,
                pgw_s5c_port=pgw.s5c_port,
                trace_callback=_on_trace,
                local_clock=clock,
            )
            await sgw.start()

            # 3. Start HSS on real TCP Diameter S6a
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

            # 4. Start MME on real S1AP TCP + S11 UDP, pointing to HSS (TCP) and SGW (UDP)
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

            # 5. Start eNB and connect over real TCP S1AP + AirProcess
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

            # 6. Start standalone 4G UE on AirProcess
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

            # 7. Initiate full attach autonomously over real sockets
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
                await asyncio.sleep(0.03)
                clock.advance_by(10)

            assert ue4g.state == "ATTACHED", f"UE failed to attach: state={ue4g.state}, err={ue4g.last_error}"
            assert ue4g.allocated_ip == "10.45.0.2"
            assert ue4g.default_bearer_id == 5
            assert ue4g.as_security_active is True
            assert ue4g.drb_active is True
            assert ue4g.bearer_active is True

            mme_ctx = mme.ue_contexts.get(1, {})
            assert mme_ctx.get("state") == "ATTACHED"
            assert mme_ctx.get("ue_ip") == "10.45.0.2"
            assert mme_ctx.get("modify_bearer_done") is True
            assert mme_ctx.get("bearer_active") is True

            assert len(sgw.sessions) == 1
            sgw_sess = next(iter(sgw.sessions.values()))
            assert sgw_sess["state"] == "ACTIVE"
            assert sgw_sess["ue_ip"] == "10.45.0.2"
            assert sgw_sess["enb_s1u_ip"] == "127.0.0.20"
            assert sgw_sess["enb_s1u_teid"] == 2001

            assert len(pgw.sessions) == 1
            pgw_sess = next(iter(pgw.sessions.values()))
            assert pgw_sess["ue_ip"] == "10.45.0.2"
            assert pgw_sess["state"] == "ACTIVE"

        finally:
            if ue4g:
                ue4g.stop()
            if enb:
                await enb.stop()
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
            clock.close()
            writer.close()
            await asyncio.sleep(0.05)

        return pcapng_path

    pcapng_path = asyncio.run(asyncio.wait_for(_test(), timeout=25.0))

    # 8. Unconditional tshark validation (0 malformed, strict independent filters, ascending frame order)
    assert os.path.exists(TSHARK), f"tshark not found at {TSHARK}"
    assert os.path.exists(pcapng_path), f"PCAPNG not found at {pcapng_path}"

    r_mal = subprocess.run([TSHARK, "-n", "-o", "nas-eps.null_decipher:FALSE", "-r", pcapng_path, "-Y", "_ws.malformed"], capture_output=True, text=True)
    assert r_mal.returncode == 0
    assert not r_mal.stdout.strip(), f"Found malformed packets in tshark:\n{r_mal.stdout}"

    # Verify strict 3GPP TS 23.401 §5.3.2.1 Attach ordering (each message independently, NO "||")
    f_esm_req = _tshark_frames(pcapng_path, "nas_eps.nas_msg_esm_type == 0xd9")
    f_esm_resp = _tshark_frames(pcapng_path, "nas_eps.nas_msg_esm_type == 0xda")
    f_ulr_ula = _tshark_frames(pcapng_path, "diameter.cmd.code == 316")
    f_cs_req = _tshark_frames(pcapng_path, "gtpv2.message_type == 32")
    f_cs_resp = _tshark_frames(pcapng_path, "gtpv2.message_type == 33")
    f_ics = _tshark_frames(pcapng_path, "s1ap.procedureCode == 9")
    f_mb_req = _tshark_frames(pcapng_path, "gtpv2.message_type == 34")
    f_mb_resp = _tshark_frames(pcapng_path, "gtpv2.message_type == 35")

    assert len(f_esm_req) >= 1, "Missing ESM Information Request (0xd9)"
    assert len(f_esm_resp) >= 1, "Missing ESM Information Response (0xda)"
    assert len(f_ulr_ula) >= 2, f"Expected ULR and ULA (cmd.code 316), got frames: {f_ulr_ula}"
    assert len(f_cs_req) >= 1, "Missing GTPv2 Create Session Request (32)"
    assert len(f_cs_resp) >= 1, "Missing GTPv2 Create Session Response (33)"
    assert len(f_ics) >= 2, f"Expected S1AP InitialContextSetupRequest & Response (proc 9), got frames: {f_ics}"
    assert len(f_mb_req) >= 1, "Missing GTPv2 Modify Bearer Request (34)"
    assert len(f_mb_resp) >= 1, "Missing GTPv2 Modify Bearer Response (35)"

    assert (
        f_esm_req[0]
        < f_esm_resp[0]
        < f_ulr_ula[0]
        < f_cs_req[0]
        < f_cs_resp[0]
        < f_ics[0]
        < f_mb_req[0]
        < f_mb_resp[0]
    ), (
        f"Out of order 4G Attach signaling: ESM_Req={f_esm_req}, ESM_Resp={f_esm_resp}, "
        f"ULR/ULA={f_ulr_ula}, CS_Req={f_cs_req}, CS_Resp={f_cs_resp}, "
        f"ICS={f_ics}, MB_Req={f_mb_req}, MB_Resp={f_mb_resp}"
    )

    # Also verify LTE RRC AS procedure messages & Attach Accept/Complete independently
    f_rrc_smc = _tshark_frames(pcapng_path, "lte-rrc.securityModeCommand_element")
    f_rrc_smcc = _tshark_frames(pcapng_path, "lte-rrc.securityModeComplete_element")
    f_rrc_cape = _tshark_frames(pcapng_path, "lte-rrc.ueCapabilityEnquiry_element")
    f_rrc_capi = _tshark_frames(pcapng_path, "lte-rrc.ueCapabilityInformation_element")
    f_rrc_recfg = _tshark_frames(pcapng_path, "lte-rrc.rrcConnectionReconfiguration_element")
    f_rrc_recfgc = _tshark_frames(pcapng_path, "lte-rrc.rrcConnectionReconfigurationComplete_element")
    f_att_acc = _tshark_frames(pcapng_path, "nas_eps.nas_msg_emm_type == 0x42")
    f_att_cmp = _tshark_frames(pcapng_path, "nas_eps.nas_msg_emm_type == 0x43")

    assert len(f_rrc_smc) >= 1, "Missing LTE RRC SecurityModeCommand"
    assert len(f_rrc_smcc) >= 1, "Missing LTE RRC SecurityModeComplete"
    assert len(f_rrc_cape) >= 1, "Missing LTE RRC UECapabilityEnquiry"
    assert len(f_rrc_capi) >= 1, "Missing LTE RRC UECapabilityInformation"
    assert len(f_rrc_recfg) >= 1, "Missing LTE RRC RRCConnectionReconfiguration"
    assert len(f_rrc_recfgc) >= 1, "Missing LTE RRC RRCConnectionReconfigurationComplete"
    assert len(f_att_acc) >= 1, "Missing Attach Accept (0x42)"
    assert len(f_att_cmp) >= 1, "Missing Attach Complete (0x43)"

    assert f_rrc_smc[0] < f_rrc_smcc[0] < f_rrc_cape[0] < f_rrc_capi[0] < f_rrc_recfg[0] < f_rrc_recfgc[0], (
        f"Out of order LTE RRC AS sequence: SMC={f_rrc_smc}, SMCC={f_rrc_smcc}, "
        f"CapE={f_rrc_cape}, CapI={f_rrc_capi}, Recfg={f_rrc_recfg}, RecfgC={f_rrc_recfgc}"
    )
    assert f_att_acc[0] < f_att_cmp[0], f"Attach Accept ({f_att_acc}) must precede Attach Complete ({f_att_cmp})"
