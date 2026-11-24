"""Task 4 (Story 6): End-to-End RLF & Re-establishment, Reject Cause, Timers T3550/T3560, and Deregistration.

Verifies over real socket stack:
1. RLF & RRC Re-establishment:
   - UE connects over AirProcess to real gNB.
   - UE moves out of coverage (UPDATE_POSITION) -> RSRP < -125 dBm -> N310 -> T310 timer.
   - T310 expiry declares Radio Link Failure (RLF).
   - UE moves back in coverage -> initiates RRCReestablishmentRequest with ShortMAC-I.
   - gNB validates ShortMAC-I -> sends RRCReestablishment -> UE sends RRCReestablishmentComplete.
   - Connection restored to RRC_CONNECTED.
2. Registration Reject by real AMF/UDM:
   - UE with unprovisioned SUPI registers.
   - AMF queries UDM via SBI HTTP -> UDM returns 404 USER_NOT_FOUND.
   - AMF sends Registration Reject with cause 3 (Illegal UE).
   - UE receives reject, invalidates USIM, transitions to 5GMM-DEREGISTERED.
3. Timers T3550 & T3560 with TCP Packet-Dropping Proxy & Virtual Clock:
   - TCP proxy intercepts gNB <-> AMF NGAP frames.
   - Drop Authentication Response -> T3560 expires (6s virtual time) -> AMF retransmits Authentication Request.
   - Drop Registration Complete -> T3550 expires (6s virtual time) -> AMF retransmits Registration Accept.
4. End-to-End Deregistration:
   - Registered UE initiates normal de-registration.
   - AMF handles Deregistration Request, sends Deregistration Accept, transitions to 5GMM-DEREGISTERED.
   - UE transitions to 5GMM-DEREGISTERED.
5. All traces written to PcapNG and verified via tshark.
"""

import asyncio
import os
import socket
import subprocess
import time
from typing import Any, Dict, List, Optional
import pytest

from emu5g.amf.n2 import AMF_DEFAULT_IP, AMF_DEFAULT_PORT, AmfN2Server
from emu5g.ausf.ue_auth import AUSF_DEFAULT_IP, AUSF_DEFAULT_PORT, AusfServer
from emu5g.collector.pcapng import PcapNGWriter
from emu5g.common.framing import async_read_frame, send_frame
from emu5g.common.simclock import LocalClock
from emu5g.gnb.broadcast import GnbBroadcaster
from emu5g.gnb.n2 import GnbN2Client
from emu5g.gnb.rrc_conn import GnbRrcConnController
from emu5g.radio.air import AirClient, AirProcess
from emu5g.udm.ueau import UDM_DEFAULT_IP, UDM_DEFAULT_PORT, UdmServer
from emu5g.ue.rrc_conn import STATE_RRC_CONNECTED, UeRrcConnController
from emu5g.ue.usim import Usim

TSHARK = os.environ.get("TSHARK", r"D:\Tools\Wireshark\tshark.exe")


class NgapDropProxy:
    """Async TCP proxy between gNB and AMF that drops specific frames for timer testing."""

    def __init__(self, target_host: str, target_port: int, listen_port: int):
        self.target_host = target_host
        self.target_port = target_port
        self.listen_port = listen_port
        self.server: Optional[asyncio.Server] = None
        self.drop_auth_response_count: int = 0
        self.dropped_auth_response: int = 0
        self.drop_reg_complete_count: int = 0
        self.dropped_reg_complete: int = 0
        self.seen_reg_accept: bool = False
        self.seen_ics_response: bool = False
        self._tasks: List[asyncio.Task] = []
        self._writers: List[asyncio.StreamWriter] = []

    async def start(self) -> None:
        self.server = await asyncio.start_server(self._handle_client, "127.0.0.1", self.listen_port)

    async def stop(self) -> None:
        for t in self._tasks:
            t.cancel()
        for w in self._writers:
            try:
                w.close()
            except Exception:
                pass
        if self.server:
            self.server.close()
            try:
                await asyncio.wait_for(self.server.wait_closed(), timeout=0.5)
            except Exception:
                pass

    async def _handle_client(self, gnb_reader: asyncio.StreamReader, gnb_writer: asyncio.StreamWriter) -> None:
        amf_reader, amf_writer = await asyncio.open_connection(
            self.target_host,
            self.target_port,
            local_addr=("127.0.0.2", 0),
        )
        self._writers.extend([gnb_writer, amf_writer])

        async def _gnb_to_amf():
            try:
                while True:
                    frame = await async_read_frame(gnb_reader)
                    if not frame:
                        break
                    # Drop plain NAS Authentication Response (contains 0x7e, 0x00, 0x57)
                    if b"\x7e\x00\x57" in frame and self.drop_auth_response_count > 0:
                        self.drop_auth_response_count -= 1
                        self.dropped_auth_response += 1
                        continue
                    # Track InitialContextSetupResponse
                    if frame.startswith(b"\x20\x0e"):
                        self.seen_ics_response = True
                        send_frame(amf_writer, frame)
                        await amf_writer.drain()
                        continue
                    # Drop Registration Complete (first UL NAS transport after ICS Response)
                    if self.seen_ics_response and self.drop_reg_complete_count > 0:
                        self.seen_ics_response = False
                        self.drop_reg_complete_count -= 1
                        self.dropped_reg_complete += 1
                        continue
                    send_frame(amf_writer, frame)
                    await amf_writer.drain()
            except asyncio.CancelledError:
                pass
            except Exception:
                pass

        async def _amf_to_gnb():
            try:
                while True:
                    frame = await async_read_frame(amf_reader)
                    if not frame:
                        break
                    # Track InitialContextSetupRequest (carries Registration Accept)
                    if frame.startswith(b"\x00\x0e"):
                        self.seen_reg_accept = True
                    send_frame(gnb_writer, frame)
                    await gnb_writer.drain()
            except asyncio.CancelledError:
                pass
            except Exception:
                pass

        t1 = asyncio.create_task(_gnb_to_amf())
        t2 = asyncio.create_task(_amf_to_gnb())
        self._tasks.extend([t1, t2])


def test_story6_e2e_rlf_and_reestablishment(tmp_path):
    """E2E Test: UE connected -> moves out of coverage -> T310 expiry -> RLF -> reestablishment in coverage."""
    async def _test():
        clock = LocalClock()
        pcapng_path = str(tmp_path / "story6_rlf_reestablishment.pcapng")
        writer = PcapNGWriter(pcapng_path)

        def _on_trace(event: Dict[str, Any]) -> None:
            writer.write_event(event)

        # 1. Start Core NFs
        udm = UdmServer(host=UDM_DEFAULT_IP, port=UDM_DEFAULT_PORT, subscribers_path="data/subscribers.yaml")
        await udm.start()

        ausf = AusfServer(host=AUSF_DEFAULT_IP, port=AUSF_DEFAULT_PORT, udm_url=f"http://{UDM_DEFAULT_IP}:{UDM_DEFAULT_PORT}")
        await ausf.start()

        amf = AmfN2Server(
            ip=AMF_DEFAULT_IP,
            port=AMF_DEFAULT_PORT,
            clock=clock,
            ausf_url=f"http://{AUSF_DEFAULT_IP}:{AUSF_DEFAULT_PORT}",
            trace_callback=_on_trace,
            auto_smc=True,
            auto_ics=True,
            auto_accept=True,
        )
        await amf.start()

        # 2. Start AirProcess and gNB
        air_config = {
            "channel": {
                "sensitivity_threshold_rsrp_dbm": -140.0,
            },
            "cells": {
                "gnb1": {"pci": 1, "position": [0.0, 0.0], "fc_ghz": 3.5, "p_tx_dbm": 43.0, "prb": 273},
            },
            "rach": {"ra_response_window_ms": 100},
        }
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            air_port = s.getsockname()[1]
        air_proc = AirProcess(host="127.0.0.1", port=air_port, clock=clock, config=air_config)
        air_proc.start()

        gnb_n2 = GnbN2Client(
            gnb_id=1,
            local_ip="127.0.0.2",
            amf_ip=AMF_DEFAULT_IP,
            amf_port=AMF_DEFAULT_PORT,
            clock=clock,
            trace_callback=_on_trace,
        )
        assert await gnb_n2.setup() is True

        gnb_air = AirClient(entity_id="gnb1", entity_type="gnb", air_port=air_port, pci=1, local_clock=clock)
        gnb_air.connect()

        gnb_rrc = GnbRrcConnController(
            cell_id=1,
            clock=clock,
            pci=1,
            trace_callback=_on_trace,
            n2_client=gnb_n2,
            air_client=gnb_air,
            require_ciphering=True,
            auto_capability_enquiry=True,
        )

        gnb_bcast = GnbBroadcaster(
            cell_id="gnb1",
            clock=clock,
            pci=1,
            broadcast_callback=lambda ev: gnb_air.send(ev),
            trace_callback=_on_trace,
        )
        gnb_bcast.start()

        # 3. Connect UE at [10.0, 0.0]
        ue_air = AirClient(entity_id="ue1", entity_type="ue", air_port=air_port, pci=1, local_clock=clock)
        ue_air.connect()
        ue_air.update_position(10.0, 0.0)

        usim = Usim(supi="imsi-001010000000001", subscribers_path="data/subscribers.yaml")
        ue_rrc = UeRrcConnController(
            ue_id="ue1",
            clock=clock,
            pci=1,
            usim=usim,
            air_client=ue_air,
            trace_callback=_on_trace,
            require_ciphering=True,
            n310_max=1,
            t310_ms=1000,
        )

        try:
            # 4. UE Initial Registration
            ue_rrc.start_connection(preamble_index=16)
            for _ in range(200):
                if ue_rrc.state == STATE_RRC_CONNECTED and ue_rrc.fgmm_state == "5GMM-REGISTERED":
                    break
                await asyncio.sleep(0.02)
                clock.advance_by(20)

            assert ue_rrc.state == STATE_RRC_CONNECTED
            assert ue_rrc.fgmm_state == "5GMM-REGISTERED"

            # 5. UE moves out of coverage (d=1000m -> RSRP ≈ -133.8 dBm < -125 dBm)
            ue_air.update_position(1000.0, 0.0)
            await asyncio.sleep(0.02)

            for _ in range(50):
                if ue_rrc.n310_counter >= 1 or ue_rrc._t310_timer_handle is not None:
                    break
                await asyncio.sleep(0.02)
                clock.advance_by(20)

            assert ue_rrc.n310_counter >= 1 or ue_rrc._t310_timer_handle is not None, "UE must register out-of-sync when RSRP < -125 dBm"
            assert ue_rrc._t310_timer_handle is not None, "T310 timer must be running"

            # 6. Advance virtual clock past t310_ms (1000 ms) to declare RLF
            for _ in range(80):
                if ue_rrc.rlf_count >= 1 or ue_rrc.rlf_declared:
                    break
                clock.advance_by(20)
                await asyncio.sleep(0.01)

            assert ue_rrc.rlf_count >= 1, "UE must increment rlf_count upon T310 expiry"
            assert ue_rrc.rlf_declared is True, "UE must declare RLF upon T310 expiry"

            # 7. UE moves back into coverage (d=10m); GnbBroadcaster broadcasts and UE autonomously performs RRC Re-establishment
            ue_air.update_position(10.0, 0.0)
            await asyncio.sleep(0.02)

            for _ in range(100):
                if ue_rrc.state == STATE_RRC_CONNECTED and gnb_rrc.ue_contexts.get(ue_rrc.c_rnti, {}).get("reestablishment_completed"):
                    break
                clock.advance_by(20)
                await asyncio.sleep(0.02)

            assert ue_rrc.state == STATE_RRC_CONNECTED, "UE must autonomously restore RRC_CONNECTED state after re-establishment"
            assert gnb_rrc.ue_contexts[ue_rrc.c_rnti].get("reestablishment_completed") is True

        finally:
            gnb_bcast.stop()
            gnb_rrc.stop()
            ue_rrc.stop()
            ue_air.close()
            gnb_air.close()
            air_proc.stop()
            await gnb_n2.disconnect()
            await amf.stop()
            await ausf.stop()
            await udm.stop()
            clock.close()
            writer.close()
            await asyncio.sleep(0.05)
            await asyncio.sleep(0.05)

        # Validate with tshark
        assert os.path.exists(pcapng_path)
        req_out = subprocess.check_output(
            [TSHARK, "-r", pcapng_path, "-Y", "nr-rrc.rrcReestablishmentRequest_element"],
            text=True,
        )
        assert len(req_out.strip()) > 0, "Pcap must contain RRCReestablishmentRequest"
        assert "rrcReestablishmentRequest" in req_out or "RRC Reestablishment Request" in req_out

        resp_out = subprocess.check_output(
            [TSHARK, "-r", pcapng_path, "-Y", "nr-rrc.rrcReestablishment_element"],
            text=True,
        )
        assert len(resp_out.strip()) > 0, "Pcap must contain RRCReestablishment"
        assert "rrcReestablishment" in resp_out or "RRC Reestablishment" in resp_out

        comp_out = subprocess.check_output(
            [TSHARK, "-r", pcapng_path, "-Y", "nr-rrc.rrcReestablishmentComplete_element"],
            text=True,
        )
        assert len(comp_out.strip()) > 0, "Pcap must contain RRCReestablishmentComplete"
        assert "rrcReestablishmentComplete" in comp_out or "RRC Reestablishment Complete" in comp_out

        malformed_out = subprocess.check_output(
            [TSHARK, "-r", pcapng_path, "-Y", "_ws.malformed"],
            text=True,
        )
        assert len(malformed_out.strip()) == 0, f"Pcap must contain 0 malformed frames: {malformed_out}"

    asyncio.run(asyncio.wait_for(_test(), timeout=20.0))


def test_story6_e2e_registration_reject_by_real_amf_udm(tmp_path):
    """E2E Test: Unknown SUPI -> real AMF/UDM returns 404 -> Registration Reject cause 3 (Illegal UE)."""
    async def _test():
        clock = LocalClock()
        pcapng_path = str(tmp_path / "story6_reg_reject.pcapng")
        writer = PcapNGWriter(pcapng_path)

        def _on_trace(event: Dict[str, Any]) -> None:
            writer.write_event(event)

        # 1. Start Core NFs
        udm = UdmServer(host=UDM_DEFAULT_IP, port=UDM_DEFAULT_PORT, subscribers_path="data/subscribers.yaml")
        await udm.start()

        ausf = AusfServer(host=AUSF_DEFAULT_IP, port=AUSF_DEFAULT_PORT, udm_url=f"http://{UDM_DEFAULT_IP}:{UDM_DEFAULT_PORT}")
        await ausf.start()

        amf = AmfN2Server(
            ip=AMF_DEFAULT_IP,
            port=AMF_DEFAULT_PORT,
            clock=clock,
            ausf_url=f"http://{AUSF_DEFAULT_IP}:{AUSF_DEFAULT_PORT}",
            trace_callback=_on_trace,
            auto_smc=True,
            auto_ics=True,
            auto_accept=True,
        )
        await amf.start()

        # 2. Start AirProcess and gNB
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            air_port = s.getsockname()[1]
        air_proc = AirProcess(host="127.0.0.1", port=air_port, clock=clock, config={"cells": {"gnb1": {"pci": 1, "position": [0.0, 0.0]}}, "rach": {"ra_response_window_ms": 100}})
        air_proc.start()

        gnb_n2 = GnbN2Client(
            gnb_id=1,
            local_ip="127.0.0.2",
            amf_ip=AMF_DEFAULT_IP,
            amf_port=AMF_DEFAULT_PORT,
            clock=clock,
            trace_callback=_on_trace,
        )
        assert await gnb_n2.setup() is True

        gnb_air = AirClient(entity_id="gnb1", entity_type="gnb", air_port=air_port, pci=1, local_clock=clock)
        gnb_air.connect()

        gnb_rrc = GnbRrcConnController(
            cell_id=1,
            clock=clock,
            pci=1,
            trace_callback=_on_trace,
            n2_client=gnb_n2,
            air_client=gnb_air,
            require_ciphering=True,
            auto_capability_enquiry=True,
        )

        # 3. Start UE with unprovisioned SUPI (imsi-001019999999999)
        ue_air = AirClient(entity_id="ue1", entity_type="ue", air_port=air_port, pci=1, local_clock=clock)
        ue_air.connect()
        ue_air.update_position(10.0, 0.0)

        unknown_usim = Usim(
            supi="imsi-001019999999999",
            k="00112233445566778899AABBCCDDEEFF",
            opc="000102030405060708090A0B0C0D0E0F",
        )
        ue_rrc = UeRrcConnController(
            ue_id="ue1",
            clock=clock,
            pci=1,
            usim=unknown_usim,
            air_client=ue_air,
            trace_callback=_on_trace,
            require_ciphering=True,
        )

        try:
            ue_rrc.start_connection(preamble_index=16)
            for _ in range(150):
                if ue_rrc.nas and ue_rrc.nas.last_registration_reject_cause is not None:
                    break
                await asyncio.sleep(0.02)
                clock.advance_by(20)

            assert ue_rrc.nas.last_registration_reject_cause == 3, "AMF/UDM must reject with cause #3 (Illegal UE)"
            assert ue_rrc.nas.state == "5GMM-DEREGISTERED"
            assert unknown_usim.is_valid is False

        finally:
            gnb_rrc.stop()
            ue_rrc.stop()
            ue_air.close()
            gnb_air.close()
            air_proc.stop()
            await gnb_n2.disconnect()
            await amf.stop()
            await ausf.stop()
            await udm.stop()
            clock.close()
            writer.close()
            await asyncio.sleep(0.05)

        # Validate with tshark
        assert os.path.exists(pcapng_path)
        rej_out = subprocess.check_output(
            [TSHARK, "-r", pcapng_path, "-Y", "nas-5gs.mm.message_type == 0x44 and nas-5gs.mm.5gmm_cause == 3"],
            text=True,
        )
        assert len(rej_out.strip()) > 0, "Pcap must contain Registration Reject with cause 3 (Illegal UE)"
        assert "Registration reject" in rej_out or "Illegal UE" in rej_out

        malformed_out = subprocess.check_output(
            [TSHARK, "-r", pcapng_path, "-Y", "_ws.malformed"],
            text=True,
        )
        assert len(malformed_out.strip()) == 0, f"Pcap must contain 0 malformed frames: {malformed_out}"

    asyncio.run(asyncio.wait_for(_test(), timeout=15.0))


def test_story6_e2e_t3560_and_t3550_drop_proxy_retransmission(tmp_path):
    """E2E Test: TCP packet dropping proxy -> T3560 and T3550 timers expire -> AMF retransmits -> Success."""
    async def _test():
        clock = LocalClock()
        pcapng_path = str(tmp_path / "story6_timers_proxy.pcapng")
        writer = PcapNGWriter(pcapng_path)

        def _on_trace(event: Dict[str, Any]) -> None:
            writer.write_event(event)

        # 1. Start Core NFs
        udm = UdmServer(host=UDM_DEFAULT_IP, port=UDM_DEFAULT_PORT, subscribers_path="data/subscribers.yaml")
        await udm.start()

        ausf = AusfServer(host=AUSF_DEFAULT_IP, port=AUSF_DEFAULT_PORT, udm_url=f"http://{UDM_DEFAULT_IP}:{UDM_DEFAULT_PORT}")
        await ausf.start()

        amf = AmfN2Server(
            ip=AMF_DEFAULT_IP,
            port=AMF_DEFAULT_PORT,
            clock=clock,
            ausf_url=f"http://{AUSF_DEFAULT_IP}:{AUSF_DEFAULT_PORT}",
            trace_callback=_on_trace,
            auto_smc=True,
            auto_ics=True,
            auto_accept=True,
            allowed_gnb_ips={"127.0.0.1", "127.0.0.2", "127.0.0.3"},
        )
        await amf.start()

        # 2. Start TCP drop proxy
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            proxy_port = s.getsockname()[1]

        proxy = NgapDropProxy(target_host=AMF_DEFAULT_IP, target_port=AMF_DEFAULT_PORT, listen_port=proxy_port)
        await proxy.start()
        proxy.drop_auth_response_count = 1
        proxy.drop_reg_complete_count = 1

        # 3. Start AirProcess and gNB connecting via proxy
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            air_port = s.getsockname()[1]
        air_proc = AirProcess(host="127.0.0.1", port=air_port, clock=clock, config={"cells": {"gnb1": {"pci": 1, "position": [0.0, 0.0]}}, "rach": {"ra_response_window_ms": 100}})
        air_proc.start()

        gnb_n2 = GnbN2Client(
            gnb_id=1,
            local_ip="127.0.0.2",
            amf_ip="127.0.0.1",
            amf_port=proxy_port,  # Connect via proxy
            clock=clock,
            trace_callback=_on_trace,
        )
        assert await gnb_n2.setup() is True

        gnb_air = AirClient(entity_id="gnb1", entity_type="gnb", air_port=air_port, pci=1, local_clock=clock)
        gnb_air.connect()

        gnb_rrc = GnbRrcConnController(
            cell_id=1,
            clock=clock,
            pci=1,
            trace_callback=_on_trace,
            n2_client=gnb_n2,
            air_client=gnb_air,
            require_ciphering=True,
            auto_capability_enquiry=True,
        )

        # 4. Connect UE
        ue_air = AirClient(entity_id="ue1", entity_type="ue", air_port=air_port, pci=1, local_clock=clock)
        ue_air.connect()
        ue_air.update_position(10.0, 0.0)

        usim = Usim(supi="imsi-001010000000001", subscribers_path="data/subscribers.yaml")
        ue_rrc = UeRrcConnController(
            ue_id="ue1",
            clock=clock,
            pci=1,
            usim=usim,
            air_client=ue_air,
            trace_callback=_on_trace,
            require_ciphering=True,
        )

        try:
            ue_rrc.start_connection(preamble_index=16)

            # Wait for proxy to drop 1st Auth Response
            for _ in range(50):
                if proxy.dropped_auth_response >= 1:
                    break
                await asyncio.sleep(0.02)
                clock.advance_by(20)

            assert proxy.dropped_auth_response == 1, "Proxy must drop 1st Auth Response"

            # Expire T3560 on AMF (6s) -> AMF retransmits Auth Request
            clock.advance_by(6000)
            await asyncio.sleep(0.05)

            # Wait for proxy to drop 1st Registration Complete
            for _ in range(80):
                if proxy.dropped_reg_complete >= 1:
                    break
                await asyncio.sleep(0.02)
                clock.advance_by(20)

            assert proxy.dropped_reg_complete == 1, "Proxy must drop 1st Registration Complete"

            # Expire T3550 on AMF (6s) -> AMF retransmits Registration Accept
            clock.advance_by(6000)
            await asyncio.sleep(0.05)

            # Registration must now complete
            for _ in range(80):
                if ue_rrc.state == STATE_RRC_CONNECTED and ue_rrc.fgmm_state == "5GMM-REGISTERED":
                    break
                await asyncio.sleep(0.02)
                clock.advance_by(20)

            assert ue_rrc.fgmm_state == "5GMM-REGISTERED", "Registration must complete after retransmissions"

        finally:
            gnb_rrc.stop()
            ue_rrc.stop()
            ue_air.close()
            gnb_air.close()
            air_proc.stop()
            await gnb_n2.disconnect()
            await proxy.stop()
            await amf.stop()
            await ausf.stop()
            await udm.stop()
            clock.close()
            writer.close()
            await asyncio.sleep(0.05)
            await asyncio.sleep(0.05)

        # Validate with tshark
        assert os.path.exists(pcapng_path)
        auth_out = subprocess.check_output(
            [TSHARK, "-r", pcapng_path, "-Y", "nas-5gs.mm.message_type == 0x56"],
            text=True,
        )
        auth_lines = [l for l in auth_out.strip().splitlines() if l.strip()]
        assert len(auth_lines) >= 2, f"Pcap must record >= 2 Auth Requests (initial + T3560 retransmission), got {len(auth_lines)}"

        acc_out = subprocess.check_output(
            [TSHARK, "-r", pcapng_path, "-Y", "nas-5gs.mm.message_type == 0x42"],
            text=True,
        )
        acc_lines = [l for l in acc_out.strip().splitlines() if l.strip()]
        assert len(acc_lines) >= 2, f"Pcap must record >= 2 Registration Accepts (initial + T3550 retransmission), got {len(acc_lines)}"

        malformed_out = subprocess.check_output(
            [TSHARK, "-r", pcapng_path, "-Y", "_ws.malformed"],
            text=True,
        )
        assert len(malformed_out.strip()) == 0, f"Pcap must contain 0 malformed frames: {malformed_out}"

    asyncio.run(asyncio.wait_for(_test(), timeout=20.0))


def test_story6_e2e_deregistration(tmp_path):
    """E2E Test: Registered UE -> initiates Deregistration Request -> AMF sends Deregistration Accept -> DEREGISTERED."""
    async def _test():
        clock = LocalClock()
        pcapng_path = str(tmp_path / "story6_deregistration.pcapng")
        writer = PcapNGWriter(pcapng_path)

        def _on_trace(event: Dict[str, Any]) -> None:
            writer.write_event(event)

        # 1. Start Core NFs
        udm = UdmServer(host=UDM_DEFAULT_IP, port=UDM_DEFAULT_PORT, subscribers_path="data/subscribers.yaml")
        await udm.start()

        ausf = AusfServer(host=AUSF_DEFAULT_IP, port=AUSF_DEFAULT_PORT, udm_url=f"http://{UDM_DEFAULT_IP}:{UDM_DEFAULT_PORT}")
        await ausf.start()

        amf = AmfN2Server(
            ip=AMF_DEFAULT_IP,
            port=AMF_DEFAULT_PORT,
            clock=clock,
            ausf_url=f"http://{AUSF_DEFAULT_IP}:{AUSF_DEFAULT_PORT}",
            trace_callback=_on_trace,
            auto_smc=True,
            auto_ics=True,
            auto_accept=True,
        )
        await amf.start()

        # 2. Start AirProcess and gNB
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            air_port = s.getsockname()[1]
        air_proc = AirProcess(host="127.0.0.1", port=air_port, clock=clock, config={"cells": {"gnb1": {"pci": 1, "position": [0.0, 0.0]}}, "rach": {"ra_response_window_ms": 100}})
        air_proc.start()

        gnb_n2 = GnbN2Client(
            gnb_id=1,
            local_ip="127.0.0.2",
            amf_ip=AMF_DEFAULT_IP,
            amf_port=AMF_DEFAULT_PORT,
            clock=clock,
            trace_callback=_on_trace,
        )
        assert await gnb_n2.setup() is True

        gnb_air = AirClient(entity_id="gnb1", entity_type="gnb", air_port=air_port, pci=1, local_clock=clock)
        gnb_air.connect()

        gnb_rrc = GnbRrcConnController(
            cell_id=1,
            clock=clock,
            pci=1,
            trace_callback=_on_trace,
            n2_client=gnb_n2,
            air_client=gnb_air,
            require_ciphering=True,
            auto_capability_enquiry=True,
        )

        # 3. Start UE registration
        ue_air = AirClient(entity_id="ue1", entity_type="ue", air_port=air_port, pci=1, local_clock=clock)
        ue_air.connect()
        ue_air.update_position(10.0, 0.0)

        usim = Usim(supi="imsi-001010000000001", subscribers_path="data/subscribers.yaml")
        ue_rrc = UeRrcConnController(
            ue_id="ue1",
            clock=clock,
            pci=1,
            usim=usim,
            air_client=ue_air,
            trace_callback=_on_trace,
            require_ciphering=True,
        )

        try:
            ue_rrc.start_connection(preamble_index=16)
            for _ in range(200):
                if ue_rrc.state == STATE_RRC_CONNECTED and ue_rrc.fgmm_state == "5GMM-REGISTERED":
                    break
                await asyncio.sleep(0.02)
                clock.advance_by(20)

            assert ue_rrc.fgmm_state == "5GMM-REGISTERED"

            # 4. UE initiates Deregistration Request (normal, switch_off=False)
            ue_rrc.nas.initiate_deregistration(switch_off=False)

            # Wait for Deregistration Accept
            for _ in range(80):
                if ue_rrc.nas.state == "5GMM-DEREGISTERED":
                    break
                await asyncio.sleep(0.02)
                clock.advance_by(20)

            assert ue_rrc.nas.state == "5GMM-DEREGISTERED", "UE state must become 5GMM-DEREGISTERED"

        finally:
            gnb_rrc.stop()
            ue_rrc.stop()
            ue_air.close()
            gnb_air.close()
            air_proc.stop()
            await gnb_n2.disconnect()
            await amf.stop()
            await ausf.stop()
            await udm.stop()
            clock.close()
            writer.close()
            await asyncio.sleep(0.05)

        # Validate with tshark
        assert os.path.exists(pcapng_path)
        req_out = subprocess.check_output(
            [TSHARK, "-r", pcapng_path, "-Y", "nas-5gs.mm.message_type == 0x45"],
            text=True,
        )
        assert len(req_out.strip()) > 0, "Pcap must contain Deregistration Request"
        assert "Deregistration request" in req_out

        acc_out = subprocess.check_output(
            [TSHARK, "-r", pcapng_path, "-Y", "nas-5gs.mm.message_type == 0x46"],
            text=True,
        )
        assert len(acc_out.strip()) > 0, "Pcap must contain Deregistration Accept"
        assert "Deregistration accept" in acc_out

        malformed_out = subprocess.check_output(
            [TSHARK, "-r", pcapng_path, "-Y", "_ws.malformed"],
            text=True,
        )
        assert len(malformed_out.strip()) == 0, f"Pcap must contain 0 malformed frames: {malformed_out}"

    asyncio.run(asyncio.wait_for(_test(), timeout=15.0))
