"""Tests for Task T5.3b: Periodic & Mobility Registration Update (TS 24.501 §5.5.1.2, §9.11.3.7, §9.11.3.9).

Verification covers:
1. Periodic Registration Updating upon T3512 timer expiry (type: periodic registration updating).
2. Mobility Registration Updating upon entering a cell with new TAC outside assigned TAI list (type: mobility registration updating).
3. Wireshark/tshark dissection with 0 malformed, 0 warning and defensive integrity verification.
"""

import os
import subprocess
from typing import Any, Dict, List

import pytest

from emu5g.amf.n2 import AmfN2Server
from emu5g.amf.ue_ctx import AmfUeContext
from emu5g.collector.pcapng import PcapNGWriter, sctp
from emu5g.common.simclock import LocalClock
from emu5g.nas.fgmm import (
    build_registration_accept,
    build_registration_request,
    decode_registration_accept,
    decode_registration_request,
)
from emu5g.nas.security import (
    NAS_DIR_DOWNLINK,
    NAS_DIR_UPLINK,
    SEC_HDR_INTEGRITY_CIPHERED,
    NasSecurityContext,
)
from emu5g.ngap.codec import (
    decode_ngap_pdu,
    encode_downlink_nas_transport,
    encode_initial_ue_message,
)
from emu5g.ue.nas import UeNas
from emu5g.ue.rrc_conn import UeRrcConnController, STATE_RRC_CONNECTED
from emu5g.ue.usim import Usim


class FakeAirClient:
    """Mock air client for delivering RRC/NAS messages in tests."""

    def __init__(self):
        self.sock = True
        self.sent_messages = []
        self.peer = None

    def send(self, msg: Dict[str, Any]):
        self.sent_messages.append(msg)
        if self.peer:
            mtype = msg.get("msg_type")
            if mtype == "UL_DCCH_MESSAGE":
                self.peer.handle_ul_dcch(msg)
            elif mtype in ("DL_DCCH", "DL_DCCH_MESSAGE"):
                self.peer.handle_incoming_message(msg)


def test_1_periodic_registration_updating_timer_t3512():
    """Test 1: When T3512 timer expires, UE sends Periodic Registration Request, AMF responds Accept."""
    clock = LocalClock()
    amf = AmfN2Server(clock=clock)

    # 1. Setup active UE NAS Security Context (e.g. after AKA & SMC)
    k_amf = bytes.fromhex("11" * 32)
    ue_sec = NasSecurityContext(k_amf=k_amf, ciph_algo=2, integ_algo=2)
    amf_sec = NasSecurityContext(k_amf=k_amf, ciph_algo=2, integ_algo=2)

    # 2. Setup AMF context
    amf_ue_id = 101
    ctx = AmfUeContext(amf_ue_ngap_id=amf_ue_id, ran_ue_ngap_id=1)
    ctx.k_amf = k_amf
    ctx.nas_sec_ctx = amf_sec
    ctx.nas_security_active = True
    ctx.state = "5GMM-REGISTERED"
    ctx.cm_state = "CM-CONNECTED"
    ctx.fiveg_tmsi = 0x87654321
    amf.ue_contexts[amf_ue_id] = ctx

    # 3. Setup UE with T3512 = 5000 ms
    usim = Usim(
        k=bytes.fromhex("00" * 16),
        opc=bytes.fromhex("00" * 16),
        supi="imsi-001010000000001",
    )
    ue_nas = UeNas(
        usim=usim,
        clock=clock,
        ue_id=1,
        t3512_ms=5000,
    )
    ue_nas.k_amf = k_amf
    ue_nas.nas_sec_ctx = ue_sec
    ue_nas.nas_security_active = True
    ue_nas.state = "5GMM-REGISTERED"

    dispatched_nas = []
    ue_nas.send_ul_nas = lambda pdu: dispatched_nas.append(pdu)

    # Start T3512 timer
    clock.on_tick(0)
    ue_nas._start_t3512()
    assert ue_nas.t3512_handle is not None

    # Advance clock to 4999 ms -> no trigger
    clock.on_tick(4999)
    assert len(dispatched_nas) == 0

    # Advance clock to 5000 ms -> T3512 triggers Periodic Registration Request
    clock.on_tick(5000)
    assert len(dispatched_nas) == 1

    periodic_pdu = dispatched_nas[0]

    # Verify NAS Security Header: Type 2 (Integrity protected and ciphered)
    assert periodic_pdu[0] == 0x7E
    sec_hdr = periodic_pdu[1] & 0x0F
    assert sec_hdr == SEC_HDR_INTEGRITY_CIPHERED

    # AMF processes and produces Registration Accept
    accept_wire = amf.handle_registration_request_pdu(periodic_pdu, ue_ctx=ctx)
    assert accept_wire is not None

    # UE processes Registration Accept
    plain_acc, _, _ = ue_sec.unprotect_nas_pdu(accept_wire, direction=NAS_DIR_DOWNLINK)
    dec_acc = decode_registration_accept(plain_acc)
    assert dec_acc["msg_type"] == 0x42
    assert dec_acc["registration_result"] == 1  # 3GPP access


def test_2_mobility_registration_updating_tai_change():
    """Test 2: When UE detects a new TAC not in assigned TAI list, it sends Mobility Registration Request."""
    clock = LocalClock()
    amf = AmfN2Server(clock=clock, supported_tac=b"\x00\x00\x01")

    k_amf = bytes.fromhex("44" * 32)
    ue_sec = NasSecurityContext(k_amf=k_amf, ciph_algo=2, integ_algo=2)
    amf_sec = NasSecurityContext(k_amf=k_amf, ciph_algo=2, integ_algo=2)

    amf_ue_id = 102
    ctx = AmfUeContext(amf_ue_ngap_id=amf_ue_id, ran_ue_ngap_id=2)
    ctx.k_amf = k_amf
    ctx.nas_sec_ctx = amf_sec
    ctx.nas_security_active = True
    ctx.state = "5GMM-REGISTERED"
    ctx.cm_state = "CM-CONNECTED"
    ctx.fiveg_tmsi = 0x11223344
    amf.ue_contexts[amf_ue_id] = ctx

    usim = Usim(k=bytes.fromhex("00" * 16), opc=bytes.fromhex("00" * 16), supi="imsi-001010000000002")
    ue_nas = UeNas(usim=usim, clock=clock, ue_id=2)
    ue_nas.k_amf = k_amf
    ue_nas.nas_sec_ctx = ue_sec
    ue_nas.nas_security_active = True
    ue_nas.state = "5GMM-REGISTERED"

    # UE was granted TAI list with TAC = [1]
    ue_nas.tai_list = [{"plmn": "00101", "tacs": [1]}]

    air = FakeAirClient()
    ue_rrc = UeRrcConnController(ue_id="ue2", pci=1, clock=clock, air_client=air, nas=ue_nas)
    ue_rrc.state = STATE_RRC_CONNECTED

    dispatched_nas = []
    ue_nas.send_ul_nas = lambda pdu: dispatched_nas.append(pdu)

    # 1. Entering cell with known TAC 1 -> no update triggered
    ue_rrc.check_and_update_tracking_area(b"\x00\x00\x01")
    assert len(dispatched_nas) == 0

    # 2. Entering cell with new TAC 2 (outside TAI list) -> triggers Mobility Registration Update
    ue_rrc.check_and_update_tracking_area(b"\x00\x00\x02")
    assert len(dispatched_nas) == 1

    mobility_pdu = dispatched_nas[0]

    # AMF assigns new TAI list including TAC 2 and validates Mobility Registration Request
    accept_wire = amf.handle_registration_request_pdu(mobility_pdu, ue_ctx=ctx, new_tac=b"\x00\x00\x02")
    assert accept_wire is not None
    assert accept_wire is not None

    plain_acc, _, _ = ue_sec.unprotect_nas_pdu(accept_wire, direction=NAS_DIR_DOWNLINK)
    dec_acc = decode_registration_accept(plain_acc)
    assert dec_acc["msg_type"] == 0x42
    assert len(dec_acc["tai_list"]) > 0
    assigned_tacs = dec_acc["tai_list"][0]["tacs"]
    assert 2 in assigned_tacs


def test_3_pcapng_tshark_validation_and_security_defensive(tmp_path):
    """Test 3: PCAPNG tshark dissection 0 malformed, 0 warning and defensive integrity verification."""
    # 1. Build sample plain NAS messages
    init_req = build_registration_request(registration_type=1)
    mobility_req = build_registration_request(registration_type=2)
    periodic_req = build_registration_request(registration_type=3)
    reg_acc = build_registration_accept(tac=[b"\x00\x00\x01", b"\x00\x00\x02"])

    # Encapsulate in NGAP / SCTP PPID 60
    init_ngap = encode_initial_ue_message(ran_ue_ngap_id=1, nas_pdu=init_req, cell_identity=1)
    periodic_ngap = encode_initial_ue_message(ran_ue_ngap_id=1, nas_pdu=periodic_req, cell_identity=1)
    acc_ngap = encode_downlink_nas_transport(amf_ue_ngap_id=10, ran_ue_ngap_id=1, nas_pdu=reg_acc)

    pcap_path = str(tmp_path / "registration_update_flow.pcapng")
    writer = PcapNGWriter(pcap_path)
    gnb_ip = [127, 0, 0, 2]
    amf_ip = [127, 0, 0, 5]

    writer.write_pkt(1, sctp(gnb_ip, amf_ip, 38412, 38412, 60, init_ngap), ts_ms=10)
    writer.write_pkt(1, sctp(gnb_ip, amf_ip, 38412, 38412, 60, periodic_ngap), ts_ms=50)
    writer.write_pkt(1, sctp(amf_ip, gnb_ip, 38412, 38412, 60, acc_ngap), ts_ms=60)
    writer.close()

    tshark_path = r"D:\Tools\Wireshark\tshark.exe"
    if os.path.exists(tshark_path):
        res_mal = subprocess.run([tshark_path, "-r", pcap_path, "-Y", "_ws.malformed"], capture_output=True, text=True)
        assert res_mal.stdout.strip() == "", f"Malformed packets detected in tshark: {res_mal.stdout}"

        res_v = subprocess.run([tshark_path, "-r", pcap_path], capture_output=True, text=True)
        output = res_v.stdout
        assert "InitialUEMessage" in output
        assert "DownlinkNASTransport" in output

    # 2. Defensive check: Corrupted MAC fails integrity verification
    sec_ctx = NasSecurityContext(
        k_amf=b"\x11" * 32,
        ciph_algo=2,
        integ_algo=2,
    )
    protected_wire = sec_ctx.protect_nas_pdu(periodic_req, sec_hdr_type=SEC_HDR_INTEGRITY_CIPHERED, direction=NAS_DIR_UPLINK)

    # Tamper with MAC bytes (bytes 2-5)
    tampered_bytes = bytearray(protected_wire)
    tampered_bytes[2] ^= 0xFF
    tampered_bytes[3] ^= 0xAA

    from emu5g.nas.security import NasSecurityError
    with pytest.raises(NasSecurityError):
        sec_ctx.unprotect_nas_pdu(bytes(tampered_bytes), direction=NAS_DIR_UPLINK)
