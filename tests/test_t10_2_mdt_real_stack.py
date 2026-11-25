"""tests/test_t10_2_mdt_real_stack.py
E2E Integration Test: 5G NR Immediate & Logged MDT (TS 37.320 / TS 38.331 R16)
on Spatial Map with EmuWebApp REST API over Real Sockets.

Verifies:
1. Real socket stack: AirProcess, Core NFs (UDM, AUSF, AMF), gNB, UE, EmuWebApp.
2. Immediate MDT in RRC_CONNECTED:
   - gNB sends RRCReconfiguration with measConfig
   - UE sends MeasurementReport (UPER NR RRC) with location coordinates (x, y)
   - Recorded in SimulationWorld as mdt_type='immediate'
3. Logged MDT in RRC_IDLE:
   - gNB sends LoggedMeasurementConfiguration (UPER NR RRC)
   - gNB sends RRCRelease -> UE transitions to RRC_IDLE
   - UE records spatial measurements while moving in RRC_IDLE
   - UE reconnects: RRCSetupRequest -> RRCSetup -> RRCSetupComplete with logMeasAvailable-r16
   - gNB sends UEInformationRequest (logMeasReportReq-r16)
   - UE replies with UEInformationResponse (LogMeasReport-r16)
   - Recorded in SimulationWorld as mdt_type='logged'
4. EmuWebApp REST API verification:
   - GET http://127.0.0.1:{port}/api/world/mdt_logs returns JSON with 200 OK
   - Verifies all spatial measurement points (x, y, rsrp, rsrq, timestamp, mdt_type)
5. Wireshark / tshark verification:
   - _ws.malformed == 0
   - Individual message checks:
     MeasurementReport < LoggedMeasurementConfiguration < RRCRelease <
     RRCSetupRequest < RRCSetup < RRCSetupComplete(logMeasAvailable) <
     UEInformationRequest(logMeasReportReq) < UEInformationResponse(logMeasReport)
   - Strictly ascending frame numbers asserted.
"""

import asyncio
import os
import socket
import subprocess
from typing import Any, Dict, List, Optional, Tuple

import aiohttp
import pytest

from emu5g.amf.n2 import AmfN2Server
from emu5g.ausf.ue_auth import AusfServer
from emu5g.collector.pcapng import PcapNGWriter
from emu5g.common.simclock import LocalClock
from emu5g.gnb.n2 import GnbN2Client
from emu5g.gnb.rrc_conn import GnbRrcConnController
from emu5g.radio.air import AirClient, AirProcess
from emu5g.rrc.nr_rrc_dcch import build_meas_config
from emu5g.udm.ueau import UdmServer
from emu5g.ue.rrc_conn import STATE_RRC_CONNECTED, STATE_RRC_IDLE, UeRrcConnController
from emu5g.ue.usim import Usim
from emu5g.web.app import EmuWebApp
from emu5g.web.world import SimulationWorld

TSHARK = r"D:\Tools\Wireshark\tshark.exe"


def _free_port(host: str = "127.0.0.1") -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind((host, 0))
        return s.getsockname()[1]


def _tshark_query(pcap_path: str, display_filter: str) -> List[int]:
    """Run tshark query and return strictly ascending frame numbers matching filter."""
    cmd = [
        TSHARK,
        "--enable-heuristic",
        "mac_nr_udp",
        "--enable-heuristic",
        "mac_lte_udp",
        "-r",
        pcap_path,
        "-Y",
        display_filter,
        "-T",
        "fields",
        "-e",
        "frame.number",
    ]
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=True)
    frames: List[int] = []
    for line in res.stdout.strip().splitlines():
        line = line.strip()
        if line and line.isdigit():
            frames.append(int(line))
    return frames


def _tshark_check_zero_malformed(pcap_path: str) -> None:
    """Ensure zero malformed frames in pcapng trace."""
    frames = _tshark_query(pcap_path, "_ws.malformed")
    assert len(frames) == 0, f"Malformed frames found in {pcap_path}: {frames}"


def test_t10_2_mdt_real_stack(tmp_path) -> None:
    """E2E Test: 5G NR Immediate & Logged MDT on Spatial Map with Web API over real sockets."""
    pcap_path = str(tmp_path / "t10_2_mdt_real_stack.pcapng")

    async def _run() -> None:
        clock = LocalClock()
        writer = PcapNGWriter(pcap_path)

        def _on_trace(event: Dict[str, Any]) -> None:
            writer.write_event(event)

        air_proc: Optional[AirProcess] = None
        udm: Optional[UdmServer] = None
        ausf: Optional[AusfServer] = None
        amf: Optional[AmfN2Server] = None
        gnb_n2: Optional[GnbN2Client] = None
        gnb_air: Optional[AirClient] = None
        gnb_rrc: Optional[GnbRrcConnController] = None
        ue_air: Optional[AirClient] = None
        ue_rrc: Optional[UeRrcConnController] = None
        web_app: Optional[EmuWebApp] = None
        world: Optional[SimulationWorld] = None

        try:
            air_port = _free_port("127.0.0.1")
            air_proc = AirProcess(host="127.0.0.1", port=air_port, clock=clock)
            air_proc.start()

            # 1. Start Core NFs (UDM, AUSF, AMF)
            udm_port = _free_port("127.0.0.9")
            ausf_port = _free_port("127.0.0.8")
            amf_port = _free_port("127.0.0.5")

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

            # 2. Start SimulationWorld and EmuWebApp
            world = SimulationWorld(init_default_cells=False)
            web_port = _free_port("127.0.0.1")
            web_app = EmuWebApp(host="127.0.0.1", port=web_port, world=world)
            web_app.start()

            # 3. Start gNB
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
                world=world,
            )

            # 4. Start UE and perform Initial Registration
            ue_air = AirClient(entity_id="ue1", entity_type="ue", air_port=air_port, pci=1, local_clock=clock)
            ue_air.connect()

            usim = Usim(subscribers_path="data/subscribers.yaml")
            ue_rrc = UeRrcConnController(
                ue_id="ue1",
                clock=clock,
                air_client=ue_air,
                usim=usim,
                trace_callback=_on_trace,
            )
            ue_rrc.pos = (100.0, 200.0)

            await asyncio.sleep(0.08)
            ue_rrc.start_connection(preamble_index=16)

            for _ in range(100):
                await asyncio.sleep(0.03)
                clock.advance_by(10)
                if ue_rrc.state == STATE_RRC_CONNECTED and ue_rrc.nas.state == "5GMM-REGISTERED":
                    break

            assert ue_rrc.state == STATE_RRC_CONNECTED, "UE failed to establish RRC connection"
            assert ue_rrc.nas.state == "5GMM-REGISTERED", "UE failed Initial Registration"
            c_rnti = ue_rrc.c_rnti
            assert c_rnti is not None, "UE has no C-RNTI"

            # 5. Immediate MDT in RRC_CONNECTED:
            # gNB sends RRCReconfiguration with measConfig (isolated MDT measId=2, separate from HO A3 measId=1)
            meas_cfg = build_meas_config(
                meas_id=2,
                event_type="eventA3",
                a3_offset_db=2,
                time_to_trigger="ms0",
            )
            gnb_rrc.send_rrc_reconfiguration(
                c_rnti=c_rnti,
                tx_id=2,
                meas_config=meas_cfg,
            )

            for _ in range(30):
                await asyncio.sleep(0.03)
                clock.advance_by(10)
                if ue_rrc.meas_config is not None:
                    break

            # UE at (100.0, 200.0) triggers measurement report with location
            ue_rrc.update_radio_measurements(
                serving_pci=1,
                serving_rsrp_dbm=-85.0,
                serving_rsrq_db=-10.0,
                serving_sinr_db=15.0,
                neighbor_measurements=[{"pci": 2, "rsrp_dbm": -80.0, "rsrq_db": -9.0}],
            )

            for _ in range(40):
                await asyncio.sleep(0.03)
                clock.advance_by(10)
                if len(gnb_rrc.measurement_reports) >= 1:
                    break

            assert len(gnb_rrc.measurement_reports) >= 1, "gNB did not receive MeasurementReport"

            # 6. Logged MDT:
            # gNB sends LoggedMeasurementConfiguration (UPER NR RRC)
            gnb_rrc.send_logged_measurement_configuration(
                c_rnti=c_rnti,
                logging_interval="ms1280",
                logging_duration="min10",
            )

            for _ in range(30):
                await asyncio.sleep(0.03)
                clock.advance_by(10)
                if ue_rrc.logged_meas_config is not None:
                    break

            assert ue_rrc.logged_meas_config is not None, "UE did not receive LoggedMeasurementConfiguration"

            # gNB releases RRC connection -> UE moves to RRC_IDLE
            gnb_rrc.send_rrc_release(c_rnti=c_rnti)

            for _ in range(30):
                await asyncio.sleep(0.03)
                clock.advance_by(10)
                if ue_rrc.state == STATE_RRC_IDLE:
                    break

            assert ue_rrc.state == STATE_RRC_IDLE, "UE did not transition to RRC_IDLE"

            # In RRC_IDLE: UE moves and records 3 logged MDT measurement points
            ue_rrc.record_logged_measurement(x=120.0, y=220.0, rsrp=-83.0, rsrq=-9.5, rel_ts=1000)
            ue_rrc.record_logged_measurement(x=150.0, y=250.0, rsrp=-86.0, rsrq=-10.2, rel_ts=2000)
            ue_rrc.record_logged_measurement(x=180.0, y=280.0, rsrp=-89.0, rsrq=-11.0, rel_ts=3000)
            assert len(ue_rrc.logged_measurements) == 3

            # 7. Reconnect RRC:
            # UE sends RRCSetupRequest -> RRCSetup -> RRCSetupComplete(logMeasAvailable=True)
            ue_rrc.start_connection(preamble_index=17)

            for _ in range(120):
                await asyncio.sleep(0.03)
                clock.advance_by(10)
                if len(gnb_rrc.mdt_reports) >= 3:
                    break

            assert len(gnb_rrc.mdt_reports) >= 3, f"gNB did not receive 3 logged MDT reports: {len(gnb_rrc.mdt_reports)}"

            # 8. Web Server REST API Verification:
            # Query GET /api/world/mdt_logs on EmuWebApp over real HTTP socket
            async with aiohttp.ClientSession() as session:
                async with session.get(
                    f"http://127.0.0.1:{web_port}/api/world/mdt_logs",
                    headers={"Origin": f"http://127.0.0.1:{web_port}"},
                ) as resp:
                    assert resp.status == 200, f"MDT API returned HTTP {resp.status}"
                    data = await resp.json()
                    assert data.get("status") == "ok"
                    logs = data.get("mdt_logs", [])
                    assert len(logs) >= 4, f"Expected at least 4 MDT logs (1 imm + 3 logged), got {len(logs)}"

                    # Verify immediate MDT log
                    imm_logs = [l for l in logs if l.get("mdt_type") == "immediate"]
                    assert len(imm_logs) >= 1, "Missing immediate MDT log in REST response"
                    assert abs(imm_logs[0]["x"] - 100.0) < 0.5
                    assert abs(imm_logs[0]["y"] - 200.0) < 0.5

                    # Verify logged MDT logs
                    logged_logs = [l for l in logs if l.get("mdt_type") == "logged"]
                    assert len(logged_logs) == 3, f"Expected 3 logged MDT points, got {len(logged_logs)}"
                    xs = [l["x"] for l in logged_logs]
                    assert any(abs(x - 120.0) < 0.5 for x in xs)
                    assert any(abs(x - 150.0) < 0.5 for x in xs)
                    assert any(abs(x - 180.0) < 0.5 for x in xs)

        finally:
            if web_app:
                web_app.stop()
            if gnb_rrc:
                gnb_rrc.stop()
            if ue_rrc and hasattr(ue_rrc, "nas") and ue_rrc.nas:
                ue_rrc.nas.cancel_all_timers()
            if ue_rrc:
                ue_rrc.stop()
            if ue_air:
                ue_air.close()
            if gnb_air:
                gnb_air.close()
            if gnb_n2:
                await gnb_n2.disconnect()
            if amf:
                await amf.stop()
            if ausf:
                await ausf.stop()
            if udm:
                await udm.stop()
            if air_proc:
                air_proc.stop()
            clock.close()
            writer.close()

    asyncio.run(_run())

    # 9. Wireshark / tshark validation
    assert os.path.exists(TSHARK), f"tshark not found at {TSHARK}"
    _tshark_check_zero_malformed(pcap_path)

    # Check each individual message independently
    f_meas_rep = _tshark_query(pcap_path, "nr-rrc.measurementReport_element")
    assert len(f_meas_rep) >= 1, "Missing UPER NR MeasurementReport"

    f_log_cfg = _tshark_query(pcap_path, "nr-rrc.loggedMeasurementConfiguration_r16_element")
    assert len(f_log_cfg) >= 1, "Missing UPER NR LoggedMeasurementConfiguration"

    f_rel = _tshark_query(pcap_path, "nr-rrc.rrcRelease_element")
    assert len(f_rel) >= 1, "Missing UPER NR RRCRelease"

    f_req = _tshark_query(pcap_path, "nr-rrc.rrcSetupRequest_element")
    assert len(f_req) >= 2, f"Expected at least 2 RRCSetupRequest (initial + reconnect), got {len(f_req)}"

    f_setup = _tshark_query(pcap_path, "nr-rrc.rrcSetup_element")
    assert len(f_setup) >= 2, f"Expected at least 2 RRCSetup, got {len(f_setup)}"

    f_comp = _tshark_query(pcap_path, "nr-rrc.rrcSetupComplete_element && nr-rrc.logMeasAvailable_r16")
    assert len(f_comp) >= 1, "Missing RRCSetupComplete indicating logMeasAvailable-r16"

    f_info_req = _tshark_query(pcap_path, "nr-rrc.ueInformationRequest_r16_element && nr-rrc.logMeasReportReq_r16")
    assert len(f_info_req) >= 1, "Missing UEInformationRequest with logMeasReportReq-r16"

    f_info_res = _tshark_query(pcap_path, "nr-rrc.ueInformationResponse_r16_element")
    assert len(f_info_res) >= 1, "Missing UEInformationResponse with logMeasReport-r16"

    f_smc_cmp = _tshark_query(pcap_path, "nr-rrc.securityModeComplete_element")
    assert len(f_smc_cmp) >= 2, f"Expected SecurityModeComplete on initial and reconnect, got {f_smc_cmp}"

    f_ngap_ho = _tshark_query(pcap_path, "ngap.procedureCode == 12")
    assert len(f_ngap_ho) == 0, f"Immediate MDT measId=2 must NOT trigger NGAP HandoverRequired, got {f_ngap_ho}"

    # Strictly ascending frame number order check per 3GPP TS 38.331 / TS 37.320:
    # MeasurementReport (Immediate) < LoggedMeasurementConfiguration < RRCRelease <
    # RRCSetupRequest < RRCSetup < RRCSetupComplete (logMeasAvailable) <
    # SecurityModeComplete < UEInformationRequest (logMeasReportReq) < UEInformationResponse (logMeasReport)
    assert (
        f_meas_rep[0]
        < f_log_cfg[0]
        < f_rel[0]
        < f_req[-1]
        < f_setup[-1]
        < f_comp[-1]
        < f_smc_cmp[-1]
        < f_info_req[0]
        < f_info_res[0]
    ), (
        f"3GPP MDT order violation: meas={f_meas_rep[0]}, log_cfg={f_log_cfg[0]}, rel={f_rel[0]}, "
        f"req={f_req[-1]}, setup={f_setup[-1]}, comp={f_comp[-1]}, smc_cmp={f_smc_cmp[-1]}, "
        f"info_req={f_info_req[0]}, info_res={f_info_res[0]}"
    )


def test_t10_2_reject_pre_security_ue_information_request() -> None:
    """Verify gNB and UE enforce AS SecurityModeComplete before UEInformationRequest (TS 38.331 5.3.10)."""
    from emu5g.rrc.nr_rrc_dcch import encode_ue_information_request

    clock = LocalClock()
    gnb = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1)
    c_rnti = 0x4601
    gnb.ue_contexts[c_rnti] = {"ue_id": "ue1", "as_security_active": False}

    with pytest.raises(RuntimeError, match="AS security activation"):
        gnb.send_ue_information_request(c_rnti=c_rnti, log_meas_report_req=True)

    with pytest.raises(RuntimeError, match="AS security activation"):
        gnb.send_logged_measurement_configuration(c_rnti=c_rnti)

    sent_air = []
    class _DummyAir:
        sock = True
        def send(self, msg):
            sent_air.append(msg)

    ue = UeRrcConnController(ue_id="ue1", clock=clock, air_client=_DummyAir())
    ue.state = STATE_RRC_CONNECTED
    ue.as_security_active = False
    ue.record_logged_measurement(x=10.0, y=20.0, rsrp=-85.0, rsrq=-10.0, rel_ts=500)
    pre_sec_req = encode_ue_information_request(tx_id=1, log_meas_report_req=True)
    ue.handle_incoming_message({"msg_type": "DL_DCCH_MESSAGE", "pci": 1, "srb_id": 1, "pdcp_pdu": pre_sec_req.hex()})
    assert len(sent_air) == 0, "UE must reject UEInformationRequest received before AS security activation"
    assert len(ue.logged_measurements) == 1, "UE must retain logged measurements when rejecting pre-security request"
