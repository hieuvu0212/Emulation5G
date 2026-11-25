"""Integration tests for Task T7.5: 4G VoLTE IMS Service & Dedicated Bearer QCI 1 over Real Sockets.

Verifies:
1. Full end-to-end Initial Attach (Default EPS Bearer EBI=5, IP 10.45.0.2) over real AirProcess,
   TCP S1AP, UDP S11, TCP S6a, UDP S5-C sockets.
2. Real SIP IMS registration over UDP to P-CSCF:
   REGISTER -> 401 Unauthorized (IMS-AKA challenge) -> REGISTER (digest auth) -> 200 OK.
3. VoLTE Call Setup & Dedicated Bearer (QCI 1) Activation:
   UE sends SIP INVITE (audio SDP) -> P-CSCF sends Diameter Rx AAR (cmd 265) over TCP to PCRF
   -> PCRF replies Diameter Rx AAA -> PCRF sends Diameter Gx RAR (cmd 258, rule="volte-voice", QCI=1)
   over TCP to PGW -> PGW replies Diameter Gx RAA -> PGW sends GTPv2 Create Bearer Request (type 95,
   EBI=6, QCI=1) over UDP S5-C to SGW -> SGW forwards GTPv2 Create Bearer Request over UDP S11 to MME
   -> MME sends S1AP E-RABSetupRequest (code 5) over TCP S1AP to eNB -> eNB configures dedicated radio
   bearer DRB2 via LTE RRC RRCConnectionReconfiguration -> UE applies DRB2 and replies
   RRCConnectionReconfigurationComplete + NAS Activate Dedicated EPS Bearer Context Accept -> eNB sends
   S1AP E-RABSetupResponse (code 5) to MME -> MME sends GTPv2 Create Bearer Response (type 96) over UDP S11
   to SGW -> SGW forwards to PGW -> P-CSCF progresses SIP dialog (183 Session Progress -> PRACK -> 200 OK
   -> UPDATE -> 200 OK -> 180 Ringing -> 200 OK -> ACK) -> Active VoLTE call established.
4. VoLTE Call Teardown & Dedicated Bearer Release:
   UE sends SIP BYE -> P-CSCF replies 200 OK -> PGW sends GTPv2 Delete Bearer Request (type 99) over UDP S5-C
   to SGW -> SGW forwards over UDP S11 to MME -> MME sends S1AP E-RABReleaseCommand (code 7) to eNB
   -> eNB replies S1AP E-RABReleaseResponse (code 7) -> MME sends GTPv2 Delete Bearer Response (type 100)
   over UDP S11 to SGW -> SGW forwards to PGW -> Dedicated bearer cleanly cleared on all nodes.
5. Wireshark / tshark validation:
   - Zero malformed packets (_ws.malformed == 0) with -o nas-eps.null_decipher:FALSE.
   - All messages checked individually without '||'.
   - Strictly ascending frame.number assertions matching 3GPP TS 23.401 §5.4.1 / §5.4.4.2 & TS 23.228.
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
from emu5g.epc.pcrf import PcrfNode
from emu5g.epc.pcscf import PcscfNode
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
    lines = [x.strip() for x in res.stdout.strip().split("\n") if x.strip()]
    frames: List[int] = []
    for line in lines:
        for token in line.split():
            try:
                frames.append(int(token))
            except ValueError:
                pass
    return sorted(frames)


def _tshark_check_zero_malformed(pcap_path: str) -> None:
    """Validate that the PCAPNG file contains zero malformed packets."""
    cmd = [
        TSHARK,
        "-r",
        pcap_path,
        "-o",
        "nas-eps.null_decipher:FALSE",
        "-T",
        "fields",
        "-e",
        "frame.number",
        "-e",
        "_ws.col.Protocol",
        "-e",
        "_ws.malformed",
        "-e",
        "_ws.expert.severity",
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    for line in res.stdout.strip().split("\n"):
        if not line:
            continue
        parts = line.split("\t")
        frame_num = parts[0]
        malformed = parts[2] if len(parts) > 2 else ""
        severity = parts[3] if len(parts) > 3 else ""
        assert malformed == "", f"Frame {frame_num} is malformed: {line}"
        if severity:
            try:
                sev_val = int(severity.split(",")[0])
                assert sev_val < 6291456, f"Frame {frame_num} has error severity {sev_val}: {line}"
            except ValueError:
                pass


def test_volte_ims_service_and_dedicated_bearer_real_sockets(tmp_path) -> None:
    """End-to-end integration test of 4G VoLTE IMS voice & dedicated bearer QCI 1 over real sockets."""
    pcap_path = str(tmp_path / "volte_real_stack.pcapng")

    async def _run() -> None:
        writer = PcapNGWriter(pcap_path)
        clock = LocalClock()
        air_proc: Optional[AirProcess] = None
        pgw: Optional[PgwNode] = None
        sgw: Optional[SgwNode] = None
        hss: Optional[HssNode] = None
        mme: Optional[MmeNode] = None
        enb: Optional[EnbNode] = None
        pcrf: Optional[PcrfNode] = None
        pcscf: Optional[PcscfNode] = None
        ue4g: Optional[Ue4gNode] = None

        def _on_trace(event: Dict[str, Any]) -> None:
            writer.write_event(event)

        try:
            air_port = _free_port()
            air_proc = AirProcess(port=air_port, clock=clock, config={"rach": {"ra_response_window_ms": 100}})
            air_proc.start()

            # 1. Start EPC Core NFs
            pgw = PgwNode(
                s5c_port=0,
                s5u_port=0,
                gx_port=0,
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

            enb = EnbNode(
                sgw_s1u_port=sgw.s1u_port,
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
            )
            await enb.start()
            sgw.enb_s1u_port = enb.s1u_port
            enb.setup_air(air_port=air_port, local_clock=clock)
            await enb.connect_mme()

            # 2. Start PCRF & P-CSCF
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
            )
            ue4g.connect_air()
            await asyncio.sleep(0.15)

            await ue4g.start_attach()

            # Drive clock until UE is ATTACHED with Default EPS Bearer (EBI=5)
            for _ in range(120):
                await asyncio.sleep(0.03)
                clock.advance_by(10)
                if ue4g.state == "ATTACHED" and ue4g.drb_active:
                    break

            assert ue4g.state == "ATTACHED", f"UE failed to attach, current state={ue4g.state}"
            assert ue4g.allocated_ip == "10.45.0.2"
            assert ue4g.default_bearer_id == 5

            # 4. Start SIP Client & Register with P-CSCF (IMS-AKA)
            await ue4g.start_sip_client(pcscf.ip, pcscf.sip_udp_port)
            ue4g.start_sip_registration()

            for _ in range(80):
                await asyncio.sleep(0.03)
                clock.advance_by(10)
                if ue4g.sip_registered:
                    break

            assert ue4g.sip_registered is True, "UE failed SIP IMS registration"

            # 5. Start VoLTE Call (SIP INVITE with audio SDP)
            ue4g.start_volte_call(called_user="001010000000002")

            # Drive clock through Rx AAR/AAA -> Gx RAR/RAA -> GTPv2 Create Bearer -> S1AP E-RABSetup
            # -> LTE RRC Dedicated Bearer -> SIP progress dialog
            for _ in range(120):
                await asyncio.sleep(0.03)
                clock.advance_by(10)
                if ue4g.call_connected and ue4g.dedicated_bearer_active:
                    break

            assert ue4g.dedicated_bearer_active is True, "Dedicated bearer (DRB2/QCI 1) not active on UE"
            assert ue4g.drb2_active is True, "DRB2 not active on UE"
            assert ue4g.call_connected is True, "VoLTE call was not established"
            mme_ue_id = next(uid for uid, c in mme.ue_contexts.items() if c.get("imsi") == imsi)
            assert 6 in mme.ue_contexts[mme_ue_id]["bearers"], "Dedicated bearer 6 not found in MME context"
            assert mme.ue_contexts[mme_ue_id]["bearers"][6]["qci"] == 1, "Bearer 6 QCI is not 1"

            # 6. Teardown VoLTE Call (SIP BYE -> automatic Rx STR/STA -> Gx RAR remove/RAA -> Delete Bearer -> RRC DRB release)
            ue4g.end_volte_call(called_user="001010000000002")

            for _ in range(100):
                await asyncio.sleep(0.03)
                clock.advance_by(10)
                if (
                    ue4g.call_closed
                    and not ue4g.dedicated_bearer_active
                    and not ue4g.drb2_active
                    and (6 not in mme.ue_contexts[mme_ue_id].get("bearers", {}))
                ):
                    break

            assert ue4g.call_closed is True, "VoLTE call was not closed by BYE"
            assert ue4g.dedicated_bearer_active is False, "Dedicated bearer still active on UE after BYE"
            assert ue4g.drb2_active is False, "DRB2 still active on UE after BYE"
            assert 6 not in mme.ue_contexts[mme_ue_id].get("bearers", {}), "Dedicated bearer 6 not removed from MME"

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
            if air_proc:
                air_proc.stop()
            clock.close()
            writer.close()

    asyncio.run(_run())

    # 7. Wireshark / tshark unconditional validation
    assert os.path.exists(TSHARK), f"tshark not found at {TSHARK}"
    _tshark_check_zero_malformed(pcap_path)

    # Individual messages verification
    # SIP IMS registration
    f_gtp_sip = _tshark_query(pcap_path, 'gtp && sip')
    assert len(f_gtp_sip) >= 6, f"Expected SIP over GTP-U (S1-U/S5-U User Plane): {f_gtp_sip}"

    f_reg = _tshark_query(pcap_path, 'sip.CSeq.method == "REGISTER"')
    assert len(f_reg) >= 2, f"Missing SIP REGISTER frames: {f_reg}"
    f_reg1 = f_reg[0]

    f_401 = _tshark_query(pcap_path, 'sip.Status-Code == 401')
    assert len(f_401) >= 1, f"Missing SIP 401 Unauthorized: {f_401}"
    f_401_val = f_401[0]

    f_reg_auth = _tshark_query(pcap_path, 'sip.CSeq.method == "REGISTER" && sip.Authorization')
    assert len(f_reg_auth) >= 1, f"Missing SIP REGISTER with auth: {f_reg_auth}"
    f_reg2 = f_reg_auth[0]

    f_200_reg = _tshark_query(pcap_path, 'sip.Status-Code == 200 && sip.CSeq.method == "REGISTER"')
    assert len(f_200_reg) >= 1, f"Missing SIP 200 OK for REGISTER: {f_200_reg}"
    f_200_reg_val = f_200_reg[0]

    # SIP INVITE & QoS authorization (Rx/Gx)
    f_inv = _tshark_query(pcap_path, 'sip.CSeq.method == "INVITE"')
    assert len(f_inv) >= 1, f"Missing SIP INVITE: {f_inv}"
    f_inv_val = f_inv[0]

    f_aar = _tshark_query(pcap_path, 'diameter.cmd.code == 265 && diameter.flags.request == 1')
    assert len(f_aar) >= 1, f"Missing Diameter Rx AAR: {f_aar}"
    f_aar_val = f_aar[0]

    f_aaa = _tshark_query(pcap_path, 'diameter.cmd.code == 265 && diameter.flags.request == 0')
    assert len(f_aaa) >= 1, f"Missing Diameter Rx AAA: {f_aaa}"
    f_aaa_val = f_aaa[0]

    f_rar = _tshark_query(pcap_path, 'diameter.cmd.code == 258 && diameter.flags.request == 1')
    assert len(f_rar) >= 1, f"Missing Diameter Gx RAR: {f_rar}"
    f_rar_val = f_rar[0]

    f_raa = _tshark_query(pcap_path, 'diameter.cmd.code == 258 && diameter.flags.request == 0')
    assert len(f_raa) >= 1, f"Missing Diameter Gx RAA: {f_raa}"
    f_raa_val = f_raa[0]

    # Dedicated Bearer setup on GTPv2 S11, S1AP, LTE RRC
    f_cb_req = _tshark_query(pcap_path, 'gtpv2.message_type == 95 && ip.dst == 127.0.0.21')
    assert len(f_cb_req) >= 1, f"Missing GTPv2 Create Bearer Request on S11: {f_cb_req}"
    f_cb_req_val = f_cb_req[-1]

    f_erab_req = _tshark_query(pcap_path, 's1ap.procedureCode == 5 && s1ap.initiatingMessage_element')
    assert len(f_erab_req) >= 1, f"Missing S1AP E-RABSetupRequest: {f_erab_req}"
    f_erab_req_val = f_erab_req[-1]

    f_rrc_reconf = _tshark_query(pcap_path, 'lte-rrc.rrcConnectionReconfiguration_element')
    assert len(f_rrc_reconf) >= 3, f"Missing dedicated bearer setup/release RRCConnectionReconfiguration: {f_rrc_reconf}"
    f_rrc_reconf_val = f_rrc_reconf[1]

    f_rrc_cmp = _tshark_query(pcap_path, 'lte-rrc.rrcConnectionReconfigurationComplete_element')
    assert len(f_rrc_cmp) >= 3, f"Missing dedicated bearer setup/release RRCConnectionReconfigurationComplete: {f_rrc_cmp}"
    f_rrc_cmp_val = f_rrc_cmp[1]

    f_erab_res = _tshark_query(pcap_path, 's1ap.procedureCode == 5 && s1ap.successfulOutcome_element')
    assert len(f_erab_res) >= 1, f"Missing S1AP E-RABSetupResponse: {f_erab_res}"
    f_erab_res_val = f_erab_res[-1]

    f_cb_res = _tshark_query(pcap_path, 'gtpv2.message_type == 96 && ip.dst == 127.0.0.22')
    assert len(f_cb_res) >= 1, f"Missing GTPv2 Create Bearer Response on S11: {f_cb_res}"
    f_cb_res_val = f_cb_res[-1]

    # SIP call progression
    f_183 = _tshark_query(pcap_path, 'sip.Status-Code == 183')
    assert len(f_183) >= 1, f"Missing SIP 183 Session Progress: {f_183}"
    f_183_val = f_183[0]

    f_prack = _tshark_query(pcap_path, 'sip.CSeq.method == "PRACK"')
    assert len(f_prack) >= 1, f"Missing SIP PRACK: {f_prack}"
    f_prack_val = f_prack[0]

    f_200_prack = _tshark_query(pcap_path, 'sip.Status-Code == 200 && sip.CSeq.method == "PRACK"')
    assert len(f_200_prack) >= 1, f"Missing SIP 200 OK for PRACK: {f_200_prack}"
    f_200_prack_val = f_200_prack[0]

    f_update = _tshark_query(pcap_path, 'sip.CSeq.method == "UPDATE"')
    assert len(f_update) >= 1, f"Missing SIP UPDATE: {f_update}"
    f_update_val = f_update[0]

    f_200_update = _tshark_query(pcap_path, 'sip.Status-Code == 200 && sip.CSeq.method == "UPDATE"')
    assert len(f_200_update) >= 1, f"Missing SIP 200 OK for UPDATE: {f_200_update}"
    f_200_update_val = f_200_update[0]

    f_180 = _tshark_query(pcap_path, 'sip.Status-Code == 180')
    assert len(f_180) >= 1, f"Missing SIP 180 Ringing: {f_180}"
    f_180_val = f_180[0]

    f_200_inv = _tshark_query(pcap_path, 'sip.Status-Code == 200 && sip.CSeq.method == "INVITE"')
    assert len(f_200_inv) >= 1, f"Missing SIP 200 OK for INVITE: {f_200_inv}"
    f_200_inv_val = f_200_inv[0]

    f_ack = _tshark_query(pcap_path, 'sip.CSeq.method == "ACK"')
    assert len(f_ack) >= 1, f"Missing SIP ACK: {f_ack}"
    f_ack_val = f_ack[0]

    # Call teardown & bearer release
    f_bye = _tshark_query(pcap_path, 'sip.CSeq.method == "BYE"')
    assert len(f_bye) >= 1, f"Missing SIP BYE: {f_bye}"
    f_bye_val = f_bye[0]

    f_200_bye = _tshark_query(pcap_path, 'sip.Status-Code == 200 && sip.CSeq.method == "BYE"')
    assert len(f_200_bye) >= 1, f"Missing SIP 200 OK for BYE: {f_200_bye}"
    f_200_bye_val = f_200_bye[0]

    f_str = _tshark_query(pcap_path, 'diameter.cmd.code == 275 && diameter.flags.request == 1')
    assert len(f_str) >= 1, f"Missing Diameter Rx STR on BYE: {f_str}"
    f_str_val = f_str[0]

    f_sta = _tshark_query(pcap_path, 'diameter.cmd.code == 275 && diameter.flags.request == 0')
    assert len(f_sta) >= 1, f"Missing Diameter Rx STA on BYE: {f_sta}"
    f_sta_val = f_sta[0]

    assert len(f_rar) >= 2 and len(f_raa) >= 2, f"Expected Gx RAR/RAA remove after STR/STA: rar={f_rar}, raa={f_raa}"
    f_rar_rem_val = f_rar[-1]
    f_raa_rem_val = f_raa[-1]

    f_db_req = _tshark_query(pcap_path, 'gtpv2.message_type == 99')
    assert len(f_db_req) >= 2, f"Missing GTPv2 Delete Bearer Request on S5/S11: {f_db_req}"
    f_db_req_s11_val = f_db_req[-1]

    f_rel_cmd = _tshark_query(pcap_path, 's1ap.procedureCode == 7 && s1ap.initiatingMessage_element')
    assert len(f_rel_cmd) >= 1, f"Missing S1AP E-RABReleaseCommand: {f_rel_cmd}"
    f_rel_cmd_val = f_rel_cmd[-1]

    f_rrc_drb_rel = _tshark_query(pcap_path, 'lte-rrc.drb_ToReleaseList')
    assert len(f_rrc_drb_rel) >= 1, f"Missing LTE RRC drb-ToReleaseList: {f_rrc_drb_rel}"
    f_rrc_drb_rel_val = f_rrc_drb_rel[-1]

    f_rrc_rel_cmp = _tshark_query(pcap_path, 'lte-rrc.rrcConnectionReconfigurationComplete_element')
    assert len(f_rrc_rel_cmp) >= 3, f"Missing RRCConnectionReconfigurationComplete after DRB release: {f_rrc_rel_cmp}"
    f_rrc_rel_cmp_val = f_rrc_rel_cmp[-1]

    f_rel_res = _tshark_query(pcap_path, 's1ap.procedureCode == 7 && s1ap.successfulOutcome_element')
    assert len(f_rel_res) >= 1, f"Missing S1AP E-RABReleaseResponse: {f_rel_res}"
    f_rel_res_val = f_rel_res[-1]

    f_db_res = _tshark_query(pcap_path, 'gtpv2.message_type == 100 && ip.dst == 127.0.0.22')
    assert len(f_db_res) >= 1, f"Missing GTPv2 Delete Bearer Response: {f_db_res}"
    f_db_res_val = f_db_res[-1]

    # Strictly ascending 3GPP frame order assertion
    assert f_gtp_sip[0] <= f_reg1
    assert (
        f_reg1
        < f_401_val
        < f_reg2
        < f_200_reg_val
        < f_inv_val
        < f_aar_val
        < f_aaa_val
        < f_rar_val
        < f_raa_val
        < f_cb_req_val
        < f_erab_req_val
        < f_rrc_reconf_val
        < f_rrc_cmp_val
        < f_erab_res_val
        < f_cb_res_val
        < f_183_val
        < f_prack_val
        < f_200_prack_val
        < f_update_val
        < f_200_update_val
        < f_180_val
        < f_200_inv_val
        < f_ack_val
        < f_bye_val
        < f_200_bye_val
        < f_str_val
        < f_sta_val
        < f_rar_rem_val
        < f_raa_rem_val
        < f_db_req_s11_val
        < f_rel_cmd_val
        < f_rrc_drb_rel_val
        < f_rrc_rel_cmp_val
        < f_rel_res_val
        < f_db_res_val
    ), (
        f"Strict VoLTE 3GPP signaling order violated:\n"
        f"REG1({f_reg1}) < 401({f_401_val}) < REG2({f_reg2}) < 200_REG({f_200_reg_val}) < "
        f"INV({f_inv_val}) < AAR({f_aar_val}) < AAA({f_aaa_val}) < RAR({f_rar_val}) < RAA({f_raa_val}) < "
        f"CB-Req({f_cb_req_val}) < ERAB-Req({f_erab_req_val}) < RRC-Reconf({f_rrc_reconf_val}) < "
        f"RRC-Cmp({f_rrc_cmp_val}) < ERAB-Res({f_erab_res_val}) < CB-Res({f_cb_res_val}) < "
        f"183({f_183_val}) < PRACK({f_prack_val}) < 200_PRK({f_200_prack_val}) < "
        f"UPDATE({f_update_val}) < 200_UPD({f_200_update_val}) < 180({f_180_val}) < "
        f"200_INV({f_200_inv_val}) < ACK({f_ack_val}) < BYE({f_bye_val}) < 200_BYE({f_200_bye_val}) < "
        f"REL-Cmd({f_rel_cmd_val}) < REL-Res({f_rel_res_val}) < DB-Res({f_db_res_val})"
    )
